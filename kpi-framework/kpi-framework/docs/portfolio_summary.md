# Portfolio Summary: A KPI Framework for a Warehouse, Built in SQL

*Draft in my own voice. Please review before publishing.*

## Overview
- Rebuilt in SQL (SQLite) from a KPI framework I developed on real data, using synthetic data throughout so nothing confidential is shown.
- Covers five warehouse areas (Fulfilment, Shipping, Goods In, Errors, Returns) with 16 built KPIs, plus a KPI dictionary that also defines headline KPIs for four other teams.
- Skills shown: SQL (recursive queries, window functions, views, constraints), data cleaning, KPI and target design, automated tests, and clear communication of what a scorecard does and does not show.

## What I found (invented data)
- Two short-staffed weeks turned errors, returns and goods-in booking red at the same time, which suggests a shared cause rather than separate problems.
- Week 9 was amongst the quietest weeks by volume but still failed, so an orders-per-week indicator alone would not have prompted a request for agency staff. A staffing measure, such as available hours per order, would complement it.
- After extra processing capacity went live, median and 90th percentile shipping time improved by around 19% and 12%. However, the headline "shipped on the day of release" KPI did not move at all, because almost every order shipped the same day regardless.

## How I built it
- Held six tables in SQLite and wrote each KPI as a view, so every number is traceable to its definition.
- Used a calendar table with a running working-day count, so "within one working day" is a subtraction rather than a calculation repeated in every query.
- Set targets from a six-week baseline with a rule that can be explained in one sentence, and kept service levels as fixed commitments.
- Tested the SQL against independent pandas calculations for five KPIs, and checked data quality in the database with a set of views that should return no bad rows.

## Results and Reflections
- **What worked.** Keeping definitions, targets and calculations in one database made the framework easy to audit, and the tests caught edge cases early, such as returns too recent to judge.
- **What I was pleased with.** Testing how far each KPI responded to a known change showed that a headline measure can look sensible and still be blind to the thing it is meant to track.
- **What I would do differently.** On reflection, I would test each candidate KPI for sensitivity before agreeing it with the team, and use a full year of data for the baseline, including seasonality.
- **A question I would ask others.** Speed and volume KPIs can disadvantage part-time staff and those with caring responsibilities, so it is worth pairing them with a quality measure and checking how targets affect different working patterns.
