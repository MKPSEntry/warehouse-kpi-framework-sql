-- One view gives every KPI by week in long format: week_start, metric_id, value, n.
-- Weeks run Monday to Sunday. Each metric is attributed to the week the event happened:
-- shipped date for orders, arrival date for goods in and returns, occurrence date for errors.

-- Fulfilment percentiles (window functions, since SQLite has no PERCENTILE function)
CREATE VIEW v_ranked_ship_time AS
SELECT week_start, release_to_ship_min AS v,
       ROW_NUMBER() OVER (PARTITION BY week_start ORDER BY release_to_ship_min) AS rn,
       COUNT(*)     OVER (PARTITION BY week_start) AS c
FROM v_fulfilment;

CREATE VIEW v_goods_in AS
SELECT g.*, a.week_start, b.wd_index - a.wd_index AS booking_lag_wd
FROM goods_in g
JOIN dim_date a ON a.date = date(g.arrived_at)
JOIN dim_date b ON b.date = date(g.booked_in_at);

CREATE VIEW v_returns AS
SELECT r.*, a.week_start,
       i.wd_index - a.wd_index AS ir_lag_wd,
       CASE WHEN r.restocked_at IS NULL THEN NULL
            ELSE s.wd_index - i.wd_index END AS restock_lag_wd,
       i.wd_index AS ir_wd
FROM returns r
JOIN dim_date a ON a.date = date(r.parcel_arrived_at)
JOIN dim_date i ON i.date = date(r.ir_created_at)
LEFT JOIN dim_date s ON s.date = date(r.restocked_at);

CREATE VIEW v_errors AS
SELECT e.*, d.week_start FROM error_log e JOIN dim_date d ON d.date = date(e.occurred_at);

CREATE VIEW v_kpi_weekly AS
-- Fulfilment
SELECT week_start, 'FU1' AS metric_id, 100.0 * AVG(shipped_same_day) AS value, COUNT(*) AS n
FROM v_fulfilment GROUP BY week_start
UNION ALL
SELECT week_start, 'FU2', MIN(v), MAX(c) FROM v_ranked_ship_time WHERE rn >= 0.5 * c GROUP BY week_start
UNION ALL
SELECT week_start, 'FU3', MIN(v), MAX(c) FROM v_ranked_ship_time WHERE rn >= 0.9 * c GROUP BY week_start
-- Shipping against the SLA
UNION ALL
SELECT week_start, 'SH1', 100.0 * AVG(within_sla), COUNT(*) FROM v_fulfilment GROUP BY week_start
UNION ALL
SELECT week_start, 'SH2', 100.0 * AVG(within_sla), COUNT(*) FROM v_fulfilment
WHERE order_type = 'Urgent' AND before_cutoff = 1 GROUP BY week_start
UNION ALL
SELECT week_start, 'SH3', 100.0 * AVG(within_sla), COUNT(*) FROM v_fulfilment
WHERE order_type = 'Non-Urgent' GROUP BY week_start
-- Goods in
UNION ALL
SELECT week_start, 'GI1', 100.0 * AVG(received_qty = expected_qty), COUNT(*) FROM v_goods_in GROUP BY week_start
UNION ALL
SELECT week_start, 'GI2', 100.0 * AVG(booking_lag_wd <= 1), COUNT(*) FROM v_goods_in GROUP BY week_start
-- Buying: supplier on-time delivery
UNION ALL
SELECT week_start, 'BU1', 100.0 * AVG(date(arrived_at) <= expected_date), COUNT(*) FROM v_goods_in GROUP BY week_start
-- Errors (near misses are counted separately, against the week they occurred)
UNION ALL
SELECT e.week_start, 'ER1', 1000.0 * SUM(1 - e.is_near_miss) / o.orders, o.orders
FROM v_errors e JOIN v_orders_weekly o USING (week_start) GROUP BY e.week_start
UNION ALL
SELECT e.week_start, 'ER2', 1000.0 * SUM(e.error_type = 'Mispick' AND e.is_near_miss = 0) / o.orders, o.orders
FROM v_errors e JOIN v_orders_weekly o USING (week_start) GROUP BY e.week_start
UNION ALL
SELECT week_start, 'ER3',
       1.0 * SUM(is_near_miss) / NULLIF(SUM(1 - is_near_miss), 0), SUM(1 - is_near_miss)
FROM v_errors GROUP BY week_start
-- Returns
UNION ALL
SELECT week_start, 'RT1', 100.0 * AVG(ir_lag_wd <= 1), COUNT(*) FROM v_returns GROUP BY week_start
UNION ALL
-- Restock within 3 working days, restockable returns only, and only once 3 working days have passed
SELECT week_start, 'RT2', 100.0 * AVG(restock_lag_wd <= 3), COUNT(*)
FROM v_returns
WHERE status <> 'Not restockable'
  AND ir_wd + 3 <= (SELECT MAX(wd_index) FROM dim_date WHERE date <= (SELECT MAX(date(shipped_at)) FROM fulfilments))
GROUP BY week_start
UNION ALL
SELECT r.week_start, 'RT3', 1000.0 * COUNT(*) / o.orders, o.orders
FROM v_returns r JOIN v_orders_weekly o USING (week_start) GROUP BY r.week_start
-- Workload (context)
UNION ALL
SELECT week_start, 'WL1', orders, orders FROM v_orders_weekly;
