"""
Build the SQLite database: load the cleaned tables, run the SQL files in order,
then set targets from the baseline view.

Run from the project root:  python src/build_database.py
"""

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "kpi.db"
SQL_DIR = ROOT / "sql"

# Targets that are commitments (service levels), not derived from the baseline: (green, amber)
FIXED_TARGETS = {
    "SH1": (97.0, 94.0, "Service level commitment"),
    "SH2": (98.0, 95.0, "Service level commitment"),
    "SH3": (98.0, 96.0, "Service level commitment"),
}
IDEAL = {"%": 100.0}          # the best possible value for percentage metrics
STRETCH = 0.25                # green = baseline mean + 25% of the gap to the ideal
LOWER_IMPROVEMENT = 0.10      # for lower-is-better metrics, green = baseline mean less 10%


def load_tables(con):
    raw, clean = ROOT / "data/raw", ROOT / "data/clean"
    fulf = pd.read_csv(ROOT / "data/inputs/clean_fulfilments.csv")
    extra = pd.read_csv(raw / "fulfilments_extra.csv")
    fulf = fulf.merge(extra, on="fulfilment_id", validate="one_to_one")
    fulf = fulf.rename(columns={"pack_station": "pack_station"})
    cols = ["fulfilment_id", "order_type", "is_replacement", "received_at", "released_at", "picked_at",
            "packed_at", "shipped_at", "lines", "pack_station", "release_to_pick_min", "pick_to_pack_min",
            "pack_to_ship_sec"]
    fulf[cols].to_sql("fulfilments", con, if_exists="append", index=False)
    for name, table in (("goods_in", "goods_in"), ("returns", "returns"), ("errors", "error_log")):
        pd.read_csv(clean / f"{name}.csv").to_sql(table, con, if_exists="append", index=False)
    pd.read_csv(raw / "prior_year_weekly.csv").to_sql("prior_year_weekly", con, if_exists="append", index=False)
    pd.read_csv(raw / "bank_holidays.csv").to_sql("bank_holidays", con, if_exists="append", index=False)


def set_targets(con):
    base = pd.read_sql("SELECT * FROM v_baseline", con).set_index("metric_id")
    dic = pd.read_sql("SELECT metric_id, unit, direction, status FROM kpi_dictionary", con).set_index("metric_id")
    prior = pd.read_sql("SELECT orders FROM prior_year_weekly", con)["orders"]
    rows = []
    for mid, d in dic[dic["status"] == "Built"].iterrows():
        mean, sd = base.loc[mid, "mean_value"], base.loc[mid, "sd_value"]
        if mid in FIXED_TARGETS:
            g, a, method = FIXED_TARGETS[mid]
        elif mid == "WL1":
            g = float(round(np.percentile(prior, 80), -2))          # comfortable level: 80th percentile last year
            a = round(g * 1.10)
            method = "Comfortable level = 80th percentile of last year's weekly orders; amber up to 110%"
        elif d["direction"] == "Higher is better":
            ideal = IDEAL.get(d["unit"])
            g = mean + STRETCH * (ideal - mean) if ideal else mean * 1.10
            a = mean - sd
            method = "Green: baseline mean plus 25% of the gap to the ideal. Amber: baseline mean less one weekly SD"
        else:
            g, a = mean * (1 - LOWER_IMPROVEMENT), mean + sd
            method = "Green: baseline mean less 10%. Amber: baseline mean plus one weekly SD"
        rows.append((mid, mean, sd, round(float(g), 2), round(float(a), 2), method))
    con.executemany("INSERT INTO kpi_targets VALUES (?,?,?,?,?,?)", rows)


def build(db_path=DB_PATH):
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    for f in ("01_schema.sql",):
        con.executescript((SQL_DIR / f).read_text())
    load_tables(con)
    for f in ("02_dim_date.sql", "03_views_base.sql", "04_views_kpis.sql", "05_dictionary.sql", "06_views_scorecard.sql"):
        con.executescript((SQL_DIR / f).read_text())
    set_targets(con)
    con.commit()
    return con


if __name__ == "__main__":
    con = build()
    n = con.execute("SELECT COUNT(*) FROM v_kpi_weekly").fetchone()[0]
    print(f"Built {DB_PATH.name}: {n} weekly KPI values")
    print(pd.read_sql("SELECT * FROM v_dq_checks", con).to_string(index=False))
    print(pd.read_sql("SELECT metric_id, ROUND(mean_value,2) m, ROUND(sd_value,2) sd FROM v_baseline", con).to_string(index=False))
