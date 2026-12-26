-- Targets and the RAG (red / amber / green) scorecard.
-- kpi_targets is filled by src/build_database.py from the baseline view below.

CREATE TABLE kpi_targets (
    metric_id      TEXT PRIMARY KEY REFERENCES kpi_dictionary (metric_id),
    baseline_mean  REAL,
    baseline_sd    REAL,
    green          REAL NOT NULL,
    amber          REAL NOT NULL,
    method         TEXT NOT NULL
);

-- Baseline period: the first six weeks, before the extra processing capacity went live.
CREATE VIEW v_baseline AS
SELECT metric_id,
       AVG(value)                                                      AS mean_value,
       SQRT(AVG(value * value) - AVG(value) * AVG(value))              AS sd_value,
       COUNT(*)                                                        AS weeks
FROM v_kpi_weekly
WHERE week_start < '2026-04-13'
GROUP BY metric_id;

CREATE VIEW v_scorecard AS
SELECT k.week_start, k.metric_id, d.team, d.area, d.name, d.tier, d.unit, d.direction,
       ROUND(k.value, 2) AS value, k.n, CASE WHEN k.n < 30 THEN 1 ELSE 0 END AS low_volume, t.green, t.amber,
       CASE
           WHEN d.direction = 'Higher is better' THEN
                CASE WHEN k.value >= t.green THEN 'Green' WHEN k.value >= t.amber THEN 'Amber' ELSE 'Red' END
           ELSE CASE WHEN k.value <= t.green THEN 'Green' WHEN k.value <= t.amber THEN 'Amber' ELSE 'Red' END
       END AS rag
FROM v_kpi_weekly k
JOIN kpi_dictionary d USING (metric_id)
JOIN kpi_targets t USING (metric_id);

-- Workload against last year: the same week, 52 weeks earlier
CREATE VIEW v_workload AS
SELECT o.week_start, o.orders, p.orders AS same_week_last_year
FROM v_orders_weekly o
LEFT JOIN prior_year_weekly p ON p.week_start = date(o.week_start, '-364 days');
