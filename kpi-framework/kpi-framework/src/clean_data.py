"""
Clean the raw goods-in, returns and error-log tables, with a log of every rule.

Run from the project root:  python src/clean_data.py
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATE_COLS = {
    "goods_in": ["arrived_at", "booked_in_at"],
    "returns": ["parcel_arrived_at", "ir_created_at", "restocked_at"],
    "errors": ["occurred_at"],
}
ERROR_TYPES = {
    "mispick": "Mispick", "mis-pick": "Mispick", "wrong item sent": "Wrong item sent",
    "wrong item": "Wrong item sent", "incorrect address": "Incorrect address",
    "wrong address": "Incorrect address", "damaged in packing": "Damaged in packing",
    "damaged": "Damaged in packing", "missing item": "Missing item",
}
RETURN_STATUS = {"restocked": "Restocked", "awaiting restock": "Awaiting restock",
                 "not restockable": "Not restockable"}


def parse_dates(s: pd.Series) -> pd.Series:
    """Two formats appear: 2026-04-02 09:15:00 and 02/04/2026 09:15 (day first)."""
    iso = pd.to_datetime(s, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    uk = pd.to_datetime(s, format="%d/%m/%Y %H:%M", errors="coerce")
    return iso.fillna(uk)


def _dedupe(df, key, log, table):
    n = len(df)
    df = df.drop_duplicates(subset=key)
    log.append((table, "Duplicate rows removed", n - len(df)))
    return df


def _dates(df, cols, log, table):
    for c in cols:
        before = df[c].notna().sum()
        mixed = df[c].astype(str).str.contains("/", na=False).sum()
        df[c] = parse_dates(df[c])
        assert df[c].notna().sum() == before, f"{table}.{c}: a date could not be parsed"
        if mixed:
            log.append((table, f"{c}: day-first dates converted", int(mixed)))
    return df


def clean(goods_in, returns, errors):
    log = []

    g = _dedupe(goods_in.copy(), "receipt_line_id", log, "goods_in")
    g = _dates(g, DATE_COLS["goods_in"], log, "goods_in")
    n_case = int((g["supplier_code"] != g["supplier_code"].str.upper()).sum())
    g["supplier_code"] = g["supplier_code"].str.upper().str.strip()
    log.append(("goods_in", "Supplier codes upper-cased", n_case))
    neg = g["received_qty"] < 0
    g.loc[neg, "received_qty"] = g.loc[neg, "received_qty"].abs()
    log.append(("goods_in", "Negative quantities made positive (sign error)", int(neg.sum())))

    r = _dedupe(returns.copy(), "return_id", log, "returns")
    r = _dates(r, DATE_COLS["returns"], log, "returns")
    status = r["status"].str.strip().str.lower().map(RETURN_STATUS)
    log.append(("returns", "Status labels standardised", int((status != r["status"]).sum())))
    r["status"] = status

    e = _dedupe(errors.copy(), "error_id", log, "errors")
    e = _dates(e, DATE_COLS["errors"], log, "errors")
    etype = e["error_type"].str.strip().str.lower().map(ERROR_TYPES)
    log.append(("errors", "Error type labels standardised", int((etype != e["error_type"]).sum())))
    e["error_type"] = etype
    e["is_near_miss"] = e["is_near_miss"].astype(str).str.strip().str.upper().str[0].map({"Y": 1, "N": 0})

    for name, df in (("goods_in", g), ("returns", r), ("errors", e)):
        assert df.drop(columns=["restocked_at"], errors="ignore").notna().all().all(), f"{name}: unexpected blanks"
    return g, r, e, pd.DataFrame(log, columns=["table", "rule", "rows_affected"])


def run():
    raw = ROOT / "data/raw"
    g, r, e, log = clean(pd.read_csv(raw / "goods_in_raw.csv"), pd.read_csv(raw / "returns_raw.csv"),
                         pd.read_csv(raw / "error_log_raw.csv"))
    out = ROOT / "data/clean"
    out.mkdir(parents=True, exist_ok=True)
    for name, df in (("goods_in", g), ("returns", r), ("errors", e)):
        df.to_csv(out / f"{name}.csv", index=False, date_format="%Y-%m-%d %H:%M:%S")
    log.to_csv(out / "cleaning_log.csv", index=False)
    print(log.to_string(index=False))


if __name__ == "__main__":
    run()
