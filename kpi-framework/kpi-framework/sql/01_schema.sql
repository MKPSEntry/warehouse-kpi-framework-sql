-- Tables for the warehouse KPI database. All data is synthetic.
PRAGMA foreign_keys = ON;

CREATE TABLE bank_holidays (holiday_date TEXT PRIMARY KEY);

CREATE TABLE dim_date (
    date            TEXT PRIMARY KEY,   -- YYYY-MM-DD
    week_start      TEXT NOT NULL,      -- the Monday of that week
    is_working_day  INTEGER NOT NULL,   -- 1 = Monday to Friday, not a bank holiday
    wd_index        INTEGER NOT NULL    -- running count of working days; a difference = working days between
);

CREATE TABLE fulfilments (
    fulfilment_id       TEXT PRIMARY KEY,
    order_type          TEXT NOT NULL CHECK (order_type IN ('Urgent', 'Non-Urgent')),
    is_replacement      INTEGER NOT NULL,
    received_at         TEXT NOT NULL,   -- when the order arrived
    released_at         TEXT NOT NULL,   -- wave release to the warehouse
    picked_at           TEXT NOT NULL,
    packed_at           TEXT NOT NULL,
    shipped_at          TEXT NOT NULL,
    lines               INTEGER,
    pack_station        TEXT,
    release_to_pick_min REAL,
    pick_to_pack_min    REAL,
    pack_to_ship_sec    REAL
);

CREATE TABLE goods_in (
    receipt_line_id TEXT PRIMARY KEY,
    po_id           TEXT NOT NULL,
    supplier_code   TEXT NOT NULL,
    expected_qty    INTEGER NOT NULL,
    received_qty    INTEGER NOT NULL,
    expected_date   TEXT NOT NULL,
    arrived_at      TEXT NOT NULL,       -- physical arrival
    booked_in_at    TEXT NOT NULL        -- receipt created in the system
);

CREATE TABLE returns (
    return_id         TEXT PRIMARY KEY,
    parcel_arrived_at TEXT NOT NULL,
    ir_created_at     TEXT NOT NULL,     -- item receipt created
    restocked_at      TEXT,              -- blank while awaiting restock or not restockable
    status            TEXT NOT NULL CHECK (status IN ('Restocked', 'Awaiting restock', 'Not restockable'))
);

CREATE TABLE error_log (
    error_id      TEXT PRIMARY KEY,
    fulfilment_id TEXT NOT NULL REFERENCES fulfilments (fulfilment_id),
    occurred_at   TEXT NOT NULL,
    error_type    TEXT NOT NULL,
    is_near_miss  INTEGER NOT NULL CHECK (is_near_miss IN (0, 1))
);

CREATE TABLE prior_year_weekly (week_start TEXT PRIMARY KEY, orders INTEGER NOT NULL);
