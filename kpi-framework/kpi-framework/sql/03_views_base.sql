-- Enriched fulfilment view: one row per order with working-day counts and SLA result.
-- SLA rules (invented): an Urgent order received before 13:00 ships the same working day,
-- received after 13:00 the next working day; a Non-Urgent order ships within 3 working days.

CREATE VIEW v_fulfilment_base AS
SELECT f.*,
       date(f.shipped_at)                                   AS shipped_date,
       s.week_start                                         AS week_start,
       s.wd_index - r.wd_index                              AS wd_to_ship,
       CASE WHEN time(f.received_at) < '13:00:00' THEN 1 ELSE 0 END AS before_cutoff,
       CASE WHEN f.order_type = 'Urgent'
            THEN CASE WHEN time(f.received_at) < '13:00:00' THEN 0 ELSE 1 END
            ELSE 3 END                                      AS sla_working_days,
       (julianday(f.shipped_at) - julianday(f.released_at)) * 1440.0 AS release_to_ship_min,
       CASE WHEN date(f.released_at) = date(f.shipped_at) THEN 1 ELSE 0 END AS shipped_same_day
FROM fulfilments f
JOIN dim_date s ON s.date = date(f.shipped_at)
JOIN dim_date r ON r.date = date(f.received_at);

CREATE VIEW v_fulfilment AS
SELECT *, CASE WHEN wd_to_ship <= sla_working_days THEN 1 ELSE 0 END AS within_sla
FROM v_fulfilment_base;

CREATE VIEW v_orders_weekly AS
SELECT week_start, COUNT(*) AS orders FROM v_fulfilment GROUP BY week_start;

-- Data quality checks. Every check should return zero rows (the tests assert this).
CREATE VIEW v_dq_checks AS
SELECT 'fulfilment timestamps out of order' AS check_name, COUNT(*) AS bad_rows
FROM fulfilments
WHERE NOT (received_at <= released_at AND released_at <= picked_at AND picked_at <= packed_at AND packed_at <= shipped_at)
UNION ALL
SELECT 'goods in booked before arrival', COUNT(*) FROM goods_in WHERE booked_in_at < arrived_at
UNION ALL
SELECT 'goods in non-positive quantity', COUNT(*) FROM goods_in WHERE received_qty <= 0 OR expected_qty <= 0
UNION ALL
SELECT 'returns IR before arrival', COUNT(*) FROM returns WHERE ir_created_at < parcel_arrived_at
UNION ALL
SELECT 'restocked without a date', COUNT(*) FROM returns WHERE status = 'Restocked' AND restocked_at IS NULL
UNION ALL
SELECT 'restocked before IR', COUNT(*) FROM returns WHERE restocked_at < ir_created_at
UNION ALL
SELECT 'errors with no matching order', COUNT(*) FROM error_log e
WHERE NOT EXISTS (SELECT 1 FROM fulfilments f WHERE f.fulfilment_id = e.fulfilment_id)
UNION ALL
SELECT 'dates missing from calendar', COUNT(*) FROM fulfilments
WHERE date(received_at) NOT IN (SELECT date FROM dim_date);
