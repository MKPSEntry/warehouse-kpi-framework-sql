# A KPI Framework for a Warehouse, Built in SQL

A small SQLite database that defines, calculates and scores warehouse KPIs, with a weekly red/amber/green scorecard. It is a rebuild of a framework I developed on real data. **Everything here is invented**, and the framework stays at team and process level, with no individual-level views.

## The question
How do you turn a warehouse's operational data into a small set of KPIs people trust, with targets that can be defended and a scorecard that shows where to look?

## What is in the project
| Step | File | What it does |
|---|---|---|
| Raw data | `src/generate_raw_data.py` | Messy goods in, returns and error log; order types and received times; last year's volumes |
| Cleaning | `src/clean_data.py` | Logged rules for duplicates, label variants, two date formats and sign errors |
| Schema | `sql/01_schema.sql` | Tables and constraints |
| Calendar | `sql/02_dim_date.sql` | Recursive query that numbers working days |
| Base views | `sql/03_views_base.sql` | Order enrichment, SLA logic and data quality checks |
| KPI views | `sql/04_views_kpis.sql` | All KPIs by week in one long view |
| Dictionary | `sql/05_dictionary.sql` | One row per KPI: owner, direction, definition, status |
| Scorecard | `sql/06_views_scorecard.sql` | Baseline, targets and RAG status |
| Build | `src/build_database.py` | Loads the data, runs the SQL, sets targets from the baseline |
| Tests | `tests/test_pipeline.py` | 14 checks, including SQL results against independent pandas calculations |
| Analysis | `notebooks/kpi_framework.ipynb` | The scorecard and three charts |
| Summary | `docs/portfolio_summary.md` | One-page write-up |

## How to run
1. `pip install -r requirements.txt`
2. `python src/generate_raw_data.py`
3. `python src/clean_data.py`
4. `python src/build_database.py` (creates `data/kpi.db`)
5. `python -m pytest`
6. Open `notebooks/kpi_framework.ipynb`

The database can also be opened in any SQLite browser. A good first query is `SELECT * FROM v_scorecard WHERE rag = 'Red';`

## The KPIs
- **Five warehouse areas:** Fulfilment, Shipping, Goods In, Errors and Returns, each with one headline KPI and one or two supporting ones.
- **Context measures:** weekly workload against a comfortable level and the same week last year.
- **Four other teams:** one headline KPI each is defined in the dictionary. Buying is built from the same data, and the other three are marked "Defined only".

## How targets are set
- The first six weeks form the baseline.
- Green is the baseline average improved by a quarter of the gap to a perfect score (or 10% better for rates). Amber is no worse than one weekly standard deviation below the baseline average.
- Shipping service levels are fixed commitments instead.

## What the (invented) data shows
- Two short-staffed weeks turn errors, returns and goods-in booking red together, pointing to a shared cause.
- Week 9 was one of the quietest weeks by volume yet failed, so volume alone would not have flagged the need for extra staff.
- Median and 90th percentile shipping time improve by about 19% and 12% once extra capacity goes live, but the headline "shipped on the day of release" KPI does not move, because almost every order ships the same day anyway.

## Limitations
- Invented data with patterns built in, so findings show what the framework can detect, not how a real warehouse behaves.
- A six-week baseline is thin; real use would draw on a year.
- Weekly error counts are small (around ten), so rates are noisy.
- Targets derived from history can lock in poor past performance.

## Questions I would want challenged
- Do speed and volume KPIs disadvantage part-time staff, short shifts or people with caring responsibilities?
- Is each headline KPI sensitive enough to show the change it is meant to track?
