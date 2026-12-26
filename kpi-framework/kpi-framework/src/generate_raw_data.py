"""
Generate the synthetic raw inputs for the warehouse KPI framework.

Everything is invented. No real order, supplier, returns or employee data is used.

Reused:   data/inputs/clean_fulfilments.csv  (the cleaned order timings from the delay investigation)
Created:  data/raw/fulfilments_extra.csv     order type and the time each order was received
          data/raw/goods_in_raw.csv          purchase order lines received (messy)
          data/raw/returns_raw.csv           customer returns (messy)
          data/raw/error_log_raw.csv         errors and near misses (messy)
          data/raw/prior_year_weekly.csv     last year's weekly order counts
          data/raw/bank_holidays.csv
          data/raw/truth_*.csv               the correct values, used only by the tests

Built-in stories, so the scorecard has something to say:
  - Busy days and two "short-staffed" weeks (4 and 9) push up holds, lags and errors.
  - Extra processing capacity goes live on 14 April 2026 (week 7) and speeds up fulfilment.
Faults added to the raw tables: duplicate rows, label variants, two date formats,
negative quantities, and Y/N text for flags.

Run from the project root:  python src/generate_raw_data.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SEED = 42
BANK_HOLIDAYS = ["2026-04-03", "2026-04-06", "2026-05-04", "2026-05-25"]
DATA_START, DATA_END = pd.Timestamp("2026-03-02"), pd.Timestamp("2026-05-29")
SHORT_STAFFED_WEEKS = ["2026-03-23", "2026-05-04"]      # Mondays of weeks 4 and 9
SUPPLIERS = [f"S{i:02d}" for i in range(1, 13)]
SUPPLIER_DISCREPANCY = {"S07": 0.15, "S03": 0.09}         # others 5%
SUPPLIER_LATE = {"S05": 0.30}                              # others 12%


def working_days():
    days = pd.bdate_range("2025-12-01", "2026-07-31")
    return days[~days.isin(pd.to_datetime(BANK_HOLIDAYS))]


WD = working_days()
WD_POS = {d: i for i, d in enumerate(WD)}


def shift_wd(day: pd.Timestamp, n: int) -> pd.Timestamp:
    return WD[WD_POS[day.normalize()] + n]


def rand_time(day, rng, lo_h, hi_h):
    secs = rng.integers(int(lo_h * 3600), int(hi_h * 3600))
    return day.normalize() + pd.Timedelta(seconds=int(secs))


def week_monday(ts: pd.Timestamp) -> pd.Timestamp:
    return (ts - pd.Timedelta(days=ts.dayofweek)).normalize()


# ------------------------------------------------------------------ fulfilments
def build_fulfilments_extra(rng):
    f = pd.read_csv(ROOT / "data/inputs/clean_fulfilments.csv", parse_dates=["released_at", "shipped_at"])
    day = f["released_at"].dt.normalize()
    daily = day.value_counts()
    ratio = day.map(daily / daily.median())

    is_repl = rng.random(len(f)) < 0.03
    urgent = is_repl | (rng.random(len(f)) < 0.70)

    week = day.map(week_monday)
    short = week.isin(pd.to_datetime(SHORT_STAFFED_WEEKS)).to_numpy()
    p_hold = 0.025 + 0.03 * np.clip(ratio - 1, 0, None) + 0.02 * short

    received = []
    for i, (rel, d) in enumerate(zip(f["released_at"], day)):
        if rng.random() < p_hold.iloc[i]:
            hold = int(rng.integers(1, 5))
            received.append(rand_time(shift_wd(d, -hold), rng, 8, 16.5))
        elif rel.hour < 11 and rng.random() < 0.25:
            received.append(rand_time(shift_wd(d, -1), rng, 13, 17.5))
        else:
            lag = pd.Timedelta(minutes=float(rng.exponential(35)))
            r = max(rel - lag, d + pd.Timedelta(hours=6.5))
            received.append(r)
    out = pd.DataFrame({
        "fulfilment_id": f["fulfilment_id"],
        "order_type": np.where(urgent, "Urgent", "Non-Urgent"),
        "is_replacement": is_repl.astype(int),
        "received_at": pd.Series(received).dt.strftime("%Y-%m-%d %H:%M:%S"),
    })
    return out, f, ratio


# ------------------------------------------------------------------ goods in
def build_goods_in(rng, per_week=260):
    weeks = pd.date_range(DATA_START, DATA_END, freq="W-MON")
    rows = []
    n = 0
    for wk in weeks:
        wk = week_monday(wk)
        days = [d for d in WD if wk <= d < wk + pd.Timedelta(days=7)]
        short = wk in pd.to_datetime(SHORT_STAFFED_WEEKS)
        probs = [0.55, 0.25, 0.20] if short else [0.82, 0.13, 0.05]
        for _ in range(int(rng.normal(per_week, 20))):
            n += 1
            sup = rng.choice(SUPPLIERS)
            d = days[rng.integers(len(days))]
            arrived = rand_time(d, rng, 8, 15)
            expected = int(np.clip(rng.lognormal(4.2, 0.8), 12, 800))
            received = expected
            if rng.random() < SUPPLIER_DISCREPANCY.get(sup, 0.05):
                while received == expected:
                    received = max(1, int(round(expected * rng.uniform(0.5, 1.15))))
            late = rng.random() < SUPPLIER_LATE.get(sup, 0.12)
            exp_date = arrived.normalize() - pd.Timedelta(days=int(rng.integers(1, 6))) if late else \
                arrived.normalize() + pd.Timedelta(days=int(rng.integers(0, 3)))
            lag = int(rng.choice([0, 1, 2], p=probs))
            if lag == 0:
                booked = min(arrived + pd.Timedelta(hours=float(rng.uniform(1, 4))),
                             arrived.normalize() + pd.Timedelta(hours=17.5))
            else:
                booked = rand_time(shift_wd(arrived, lag), rng, 9, 15)
            rows.append({"receipt_line_id": f"GR-{100000 + n}", "po_id": f"PO-{5000 + n // 4}",
                         "supplier_code": sup, "expected_qty": expected, "received_qty": received,
                         "expected_date": exp_date.strftime("%Y-%m-%d"),
                         "arrived_at": arrived, "booked_in_at": booked})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ returns
def build_returns(rng, per_week=150):
    weeks = pd.date_range(DATA_START, DATA_END, freq="W-MON")
    end_wd = shift_wd(pd.Timestamp("2026-05-27"), 0)
    rows, n = [], 0
    for wk in weeks:
        wk = week_monday(wk)
        days = [d for d in WD if wk <= d < wk + pd.Timedelta(days=7) and d <= end_wd]
        short = wk in pd.to_datetime(SHORT_STAFFED_WEEKS)
        probs = [0.45, 0.30, 0.15, 0.10] if short else [0.70, 0.22, 0.06, 0.02]
        for _ in range(int(rng.normal(per_week, 15))):
            n += 1
            d = days[rng.integers(len(days))]
            arrived = rand_time(d, rng, 8, 15.5)
            lag = int(rng.choice([0, 1, 2, 3], p=probs))
            ir_day = shift_wd(d, lag)
            if ir_day > DATA_END:
                ir_day = DATA_END
            ir = (min(arrived + pd.Timedelta(hours=float(rng.uniform(1, 5))), d + pd.Timedelta(hours=17.5))
                  if lag == 0 else rand_time(ir_day, rng, 9, 15))
            restockable = rng.random() < 0.90
            status, restocked = "Not restockable", pd.NaT
            if restockable:
                r_lag = int(rng.choice(range(7), p=[0.15, 0.25, 0.25, 0.15, 0.10, 0.06, 0.04]))
                r_day = shift_wd(ir_day, r_lag)
                if r_day > DATA_END:
                    status = "Awaiting restock"
                else:
                    status, restocked = "Restocked", rand_time(r_day, rng, 9, 16.5)
                    if restocked < ir:
                        restocked = ir + pd.Timedelta(hours=1)
            rows.append({"return_id": f"RT-{20000 + n}", "parcel_arrived_at": arrived,
                         "ir_created_at": ir, "restocked_at": restocked, "status": status})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ errors
def build_errors(rng, fulf, ratio):
    day = fulf["released_at"].dt.normalize()
    week = day.map(week_monday)
    short = week.isin(pd.to_datetime(SHORT_STAFFED_WEEKS)).to_numpy()
    load = np.clip(ratio.to_numpy() - 1, 0, None)
    p_err = 0.0028 * (1 + 0.8 * load) * (1 + 0.7 * short)
    p_near = 0.0040 * (1 + 0.3 * load)
    is_err = rng.random(len(fulf)) < p_err
    is_near = (~is_err) & (rng.random(len(fulf)) < p_near)
    pick = fulf.loc[is_err | is_near, ["fulfilment_id", "shipped_at"]].copy()
    flags = is_near[is_err | is_near]
    types = rng.choice(["Mispick", "Wrong item sent", "Incorrect address", "Damaged in packing", "Missing item"],
                       size=len(pick), p=[0.45, 0.20, 0.15, 0.10, 0.10])
    out = pd.DataFrame({
        "error_id": [f"ER-{3000 + i}" for i in range(len(pick))],
        "fulfilment_id": pick["fulfilment_id"].to_numpy(),
        "occurred_at": pick["shipped_at"].to_numpy(),
        "error_type": types,
        "is_near_miss": flags.astype(int),
    })
    return out


def build_prior_year(rng, fulf):
    mondays = pd.date_range("2025-03-03", "2025-06-02", freq="W-MON")
    this_year = fulf.assign(wk=fulf["released_at"].dt.normalize().map(week_monday)).groupby("wk").size()
    base = float(this_year.mean()) * 0.93
    seasonal = 1 + 0.06 * np.sin(np.linspace(0, 2.5 * np.pi, len(mondays)))
    return pd.DataFrame({"week_start": mondays.strftime("%Y-%m-%d"),
                         "orders": np.round(base * seasonal * rng.normal(1, 0.03, len(mondays))).astype(int)})


# ------------------------------------------------------------------ faults
def messy_dates(series: pd.Series, rng, share=0.15) -> pd.Series:
    s = series.copy().astype(object)
    ok = series.notna()
    pick = ok & (rng.random(len(series)) < share)
    s[ok] = series[ok].dt.strftime("%Y-%m-%d %H:%M:%S")
    s[pick] = series[pick].dt.strftime("%d/%m/%Y %H:%M")
    return s


def make_messy_goods_in(truth, rng):
    d = truth.copy()
    d["arrived_at"] = messy_dates(truth["arrived_at"], rng)
    d["booked_in_at"] = messy_dates(truth["booked_in_at"], rng)
    lower = rng.random(len(d)) < 0.04
    d.loc[lower, "supplier_code"] = d.loc[lower, "supplier_code"].str.lower()
    neg = d.sample(3, random_state=1).index
    d.loc[neg, "received_qty"] = -d.loc[neg, "received_qty"]
    dups = d.sample(int(0.01 * len(d)), random_state=2)
    return pd.concat([d, dups]).sample(frac=1, random_state=3).reset_index(drop=True)


def make_messy_returns(truth, rng):
    d = truth.copy()
    for c in ["parcel_arrived_at", "ir_created_at", "restocked_at"]:
        d[c] = messy_dates(truth[c], rng)
    variants = {"Restocked": ["Restocked", "restocked ", "RESTOCKED"],
                "Awaiting restock": ["Awaiting restock", "awaiting restock"],
                "Not restockable": ["Not restockable", "Not Restockable", "not restockable"]}
    d["status"] = [rng.choice(variants[s]) if rng.random() < 0.15 else s for s in truth["status"]]
    dups = d.sample(int(0.01 * len(d)), random_state=4)
    return pd.concat([d, dups]).sample(frac=1, random_state=5).reset_index(drop=True)


def make_messy_errors(truth, rng):
    d = truth.copy()
    variants = {"Mispick": ["Mispick", "Mis-pick", "mispick"], "Wrong item sent": ["Wrong item sent", "wrong item"],
                "Incorrect address": ["Incorrect address", "Wrong address"],
                "Damaged in packing": ["Damaged in packing", "damaged"], "Missing item": ["Missing item", "missing item"]}
    d["error_type"] = [rng.choice(variants[t]) if rng.random() < 0.20 else t for t in truth["error_type"]]
    d["is_near_miss"] = [("Y" if v else "N") if rng.random() < 0.5 else ("Yes" if v else "No")
                         for v in truth["is_near_miss"]]
    d["occurred_at"] = messy_dates(pd.to_datetime(truth["occurred_at"]), rng)
    dups = d.sample(int(0.02 * len(d)), random_state=6)
    return pd.concat([d, dups]).sample(frac=1, random_state=7).reset_index(drop=True)


def generate(seed: int = SEED):
    rng = np.random.default_rng(seed)
    extra, fulf, ratio = build_fulfilments_extra(rng)
    goods = build_goods_in(rng)
    returns = build_returns(rng)
    errors = build_errors(rng, fulf, ratio)
    prior = build_prior_year(rng, fulf)
    raw = {
        "goods_in_raw": make_messy_goods_in(goods, rng),
        "returns_raw": make_messy_returns(returns, rng),
        "error_log_raw": make_messy_errors(errors, rng),
    }
    truth = {"goods_in": goods, "returns": returns, "errors": errors}
    return extra, raw, prior, truth


if __name__ == "__main__":
    extra, raw, prior, truth = generate()
    out = ROOT / "data/raw"
    out.mkdir(parents=True, exist_ok=True)
    extra.to_csv(out / "fulfilments_extra.csv", index=False)
    for name, df in raw.items():
        df.to_csv(out / f"{name}.csv", index=False)
    prior.to_csv(out / "prior_year_weekly.csv", index=False)
    pd.DataFrame({"holiday_date": BANK_HOLIDAYS}).to_csv(out / "bank_holidays.csv", index=False)
    for name, df in truth.items():
        df.to_csv(out / f"truth_{name}.csv", index=False)
    print({k: len(v) for k, v in raw.items()}, "fulfilments:", len(extra))
