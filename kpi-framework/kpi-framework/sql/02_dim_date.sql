-- Calendar table built with a recursive query. wd_index lets us count working days
-- between two events with a simple subtraction.
WITH RECURSIVE d (dt) AS (
    SELECT '2025-12-01'
    UNION ALL
    SELECT date(dt, '+1 day') FROM d WHERE dt < '2026-07-31'
),
flagged AS (
    SELECT dt,
           CASE WHEN CAST(strftime('%w', dt) AS INTEGER) BETWEEN 1 AND 5
                 AND dt NOT IN (SELECT holiday_date FROM bank_holidays)
                THEN 1 ELSE 0 END AS w
    FROM d
)
INSERT INTO dim_date (date, week_start, is_working_day, wd_index)
SELECT dt,
       date(dt, 'weekday 0', '-6 days'),
       w,
       SUM(w) OVER (ORDER BY dt)
FROM flagged;
