"""
Checks for the KPI framework. Run from the project root:  python -m pytest
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import build_database  # noqa: E402
import clean_data  # noqa: E402
import generate_raw_data as gen  # noqa: E402


@pytest.fixture(scope="session")
def generated():
    extra, raw, prior, truth = gen.generate(seed=42)
    return raw, truth


@pytest.fixture(scope="session")
def con(tmp_path_factory):
    root = Path(__file__).resolve().parents[1]
    if not (root / "data/clean/goods_in.csv").exists():
        import subprocess
        subprocess.run([sys.executable, str(root / "src/generate_raw_data.py")], check=True, cwd=root)
        subprocess.run([sys.executable, str(root / "src/clean_data.py")], check=True, cwd=root)
    return build_database.build(tmp_path_factory.mktemp("db") / "test.db")


def q(con, sql):
    return pd.read_sql(sql, con)


# ---------------------------------------------------------------- cleaning
def test_raw_tables_really_are_messy(generated):
    raw, _ = generated
    assert raw["goods_in_raw"].duplicated().any()
    assert (raw["goods_in_raw"]["received_qty"] < 0).any()
    assert raw["returns_raw"]["status"].nunique() > 3
    assert raw["error_log_raw"]["error_type"].nunique() > 5


def test_cleaning_recovers_the_truth(generated):
    raw, truth = generated
    g, r, e, log = clean_data.clean(raw["goods_in_raw"], raw["returns_raw"], raw["error_log_raw"])
    for cleaned, true, key, cols in (
        (g, truth["goods_in"], "receipt_line_id",
         ["supplier_code", "expected_qty", "received_qty", "arrived_at", "booked_in_at"]),
        (r, truth["returns"], "return_id", ["parcel_arrived_at", "ir_created_at", "status"]),
        (e, truth["errors"], "error_id", ["fulfilment_id", "error_type", "is_near_miss"]),
    ):
        assert cleaned[key].is_unique and len(cleaned) == len(true)
        a = cleaned.sort_values(key).reset_index(drop=True)[cols]
        b = true.sort_values(key).reset_index(drop=True)[cols]
        for c in cols:
            if "_at" in c:
                assert (pd.to_datetime(a[c]).dt.floor("min") == pd.to_datetime(b[c]).dt.floor("min")).all(), c
            else:
                assert (a[c].values == b[c].values).all(), c


# ---------------------------------------------------------------- database
def test_data_quality_checks_all_pass(con):
    assert q(con, "SELECT SUM(bad_rows) AS n FROM v_dq_checks")["n"][0] == 0


def test_calendar_counts_working_days(con):
    d = q(con, "SELECT * FROM dim_date").set_index("date")
    assert d.loc["2026-04-03", "is_working_day"] == 0          # Good Friday
    assert d.loc["2026-04-02", "wd_index"] + 1 == d.loc["2026-04-07", "wd_index"]   # Thu to Tue over Easter
    assert d.loc["2026-03-06", "wd_index"] + 1 == d.loc["2026-03-09", "wd_index"]   # Friday to Monday
    assert d.loc["2026-03-07", "wd_index"] == d.loc["2026-03-06", "wd_index"]       # Saturday adds nothing


def test_every_metric_has_definition_and_target(con):
    metrics = set(q(con, "SELECT DISTINCT metric_id FROM v_kpi_weekly")["metric_id"])
    built = set(q(con, "SELECT metric_id FROM kpi_dictionary WHERE status = 'Built'")["metric_id"])
    targets = set(q(con, "SELECT metric_id FROM kpi_targets")["metric_id"])
    assert metrics == built == targets
    assert len(metrics) == 16


def test_defined_only_metrics_have_no_data(con):
    defined = q(con, "SELECT metric_id FROM kpi_dictionary WHERE status = 'Defined only'")["metric_id"]
    assert len(defined) == 3
    assert not set(defined) & set(q(con, "SELECT DISTINCT metric_id FROM v_kpi_weekly")["metric_id"])


def test_green_is_always_better_than_amber(con):
    t = q(con, "SELECT t.*, d.direction FROM kpi_targets t JOIN kpi_dictionary d USING (metric_id)")
    higher = t["direction"] == "Higher is better"
    assert (t.loc[higher, "green"] >= t.loc[higher, "amber"]).all()
    assert (t.loc[~higher, "green"] <= t.loc[~higher, "amber"]).all()


def test_rag_matches_thresholds(con):
    s = q(con, "SELECT * FROM v_scorecard")
    hi = s["direction"] == "Higher is better"
    exp = np.where(hi, np.where(s["value"] >= s["green"], "Green", np.where(s["value"] >= s["amber"], "Amber", "Red")),
                   np.where(s["value"] <= s["green"], "Green", np.where(s["value"] <= s["amber"], "Amber", "Red")))
    assert (s["rag"].values == exp).all()


# ---------------------------------------------------------------- SQL against an independent pandas calculation
def _week(ts):
    ts = pd.to_datetime(ts)
    return (ts - pd.to_timedelta(ts.dt.dayofweek, unit="D")).dt.normalize().dt.strftime("%Y-%m-%d")


def _wd_index(con):
    d = q(con, "SELECT date, wd_index FROM dim_date")
    return dict(zip(d["date"], d["wd_index"]))


def _kpi(con, mid):
    return q(con, f"SELECT week_start, value FROM v_kpi_weekly WHERE metric_id = '{mid}'").set_index("week_start")["value"]


def test_shipping_sla_matches_pandas(con):
    f = q(con, "SELECT * FROM fulfilments")
    wd = _wd_index(con)
    recv, ship = f["received_at"].str[:10].map(wd), f["shipped_at"].str[:10].map(wd)
    urgent_before = (f["order_type"] == "Urgent") & (f["received_at"].str[11:] < "13:00:00")
    allowed = np.where(f["order_type"] == "Urgent", np.where(urgent_before, 0, 1), 3)
    ok = (ship - recv) <= allowed
    expected = ok.groupby(_week(f["shipped_at"])).mean() * 100
    assert np.allclose(_kpi(con, "SH1").sort_index(), expected.sort_index())


def test_goods_in_accuracy_matches_pandas(con):
    g = q(con, "SELECT * FROM goods_in")
    expected = (g["received_qty"] == g["expected_qty"]).groupby(_week(g["arrived_at"])).mean() * 100
    assert np.allclose(_kpi(con, "GI1").sort_index(), expected.sort_index())


def test_error_rate_matches_pandas(con):
    e = q(con, "SELECT * FROM error_log WHERE is_near_miss = 0")
    f = q(con, "SELECT shipped_at FROM fulfilments")
    orders = f.groupby(_week(f["shipped_at"])).size()
    errs = e.groupby(_week(e["occurred_at"])).size()
    expected = (errs / orders * 1000).dropna()
    got = _kpi(con, "ER1")
    assert np.allclose(got.loc[expected.index].sort_index(), expected.sort_index())


def test_p90_matches_pandas(con):
    f = q(con, "SELECT released_at, shipped_at FROM fulfilments")
    mins = (pd.to_datetime(f["shipped_at"]) - pd.to_datetime(f["released_at"])).dt.total_seconds() / 60
    week = _week(f["shipped_at"])
    def p90(x):
        x = np.sort(x.values)
        return x[int(np.ceil(0.9 * len(x))) - 1]
    expected = mins.groupby(week).apply(p90)
    assert np.allclose(_kpi(con, "FU3").sort_index(), expected.sort_index(), atol=1e-3)


def test_returns_within_one_day_matches_pandas(con):
    r = q(con, "SELECT * FROM returns")
    wd = _wd_index(con)
    lag = r["ir_created_at"].str[:10].map(wd) - r["parcel_arrived_at"].str[:10].map(wd)
    expected = (lag <= 1).groupby(_week(r["parcel_arrived_at"])).mean() * 100
    assert np.allclose(_kpi(con, "RT1").sort_index(), expected.sort_index())


def test_extra_capacity_shows_in_fulfilment_speed(con):
    fu2 = _kpi(con, "FU2")
    assert fu2[fu2.index >= "2026-04-13"].mean() < fu2[fu2.index < "2026-04-13"].mean() - 2
