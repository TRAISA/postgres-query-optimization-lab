# PostgreSQL Query Optimization Lab

Six slow client-facing dashboard queries made sub-second in PostgreSQL, each measured before and after the fix, with the cost of every fix stated.

![CI](https://github.com/TRAISA/postgres-query-optimization-lab/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.11-blue) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-blue) ![SQL](https://img.shields.io/badge/SQL-CTEs%20%C2%B7%20window%20functions-lightgrey)

> **Data notice:** All data in this repository is synthetic, generated inside PostgreSQL by the seeded SQL in `sql/generate/`. It is modelled on the kind of work done at Kolom.AI but contains no real Kolom.AI customer, employee or financial data. MapleCart is a fictional company. Figures are illustrative only.

**Live case study:** [postgres-query-optimization-lab.vercel.app](https://postgres-query-optimization-lab.vercel.app) · **PDF:** [5-page case study](https://postgres-query-optimization-lab.vercel.app/postgres-query-optimization-case-study.pdf)
Findings, interactive charts, trade-offs and recommendations. Both are built from the committed results by `make report` (see [`site/`](site)) and redeploy on every push.

![Before and after, all six queries](docs/images/before_after.png)

## Business Problem

MapleCart is a (fictional) Canadian online home-goods store, and a client of Kolom.AI's BI team in this scenario. Its dashboards (built in the [e-commerce revenue and retention project](https://github.com/TRAISA/ecommerce-revenue-retention-bi)) are client-facing reporting modules. As the data grew to about 600,000 orders, 1.6 million order lines and 4 million web events, the pages slowed down: the cohort retention page took more than 7 seconds to load. The goal was sub-second load times without changing a single number on the dashboards, and an honest account of what each fix costs in storage, write speed and upkeep.

## Key Results

All six dashboard queries took **8.7 s** together per round of page loads; after the fixes they take **0.48 s**. The median speed-up is **28x**, and every query now answers in under **400 ms**.

- **Every fast query returns exactly the same rows as the slow one.** The benchmark stops if they differ, and CI re-checks all six cases on a small copy of the data.
- **The biggest wins skip work instead of doing it faster.** A materialized view makes the monthly revenue chart **660x** faster (383 ms to 0.58 ms). A covering index lets the customer drill-down read **4 data pages instead of 6,301** (37x faster).
- **Query shape matters as much as indexes.** The cohort retention matrix ran 126 correlated subqueries per load and touched 77.5 GB of cached pages. Rewritten with CTEs and a window function, it reads 55 MB and is **20x** faster (7.45 s to 0.38 s), with no new database objects.
- **Every fix has a price, and it is measured.** The indexes add up to 33 MB of disk and make inserts 11% to 85% slower; the materialized view needs a 0.38 s refresh after each load.
- **Partitioning gains least today (2.9x),** because a 14-day funnel still reads about 80,000 events. Its real value is that the query no longer slows down as history grows, and old months can be dropped instantly.

## Architecture

```mermaid
flowchart LR
  G[sql/generate<br/>generate_series + setseed] --> PG[(PostgreSQL 16<br/>pg_stat_statements<br/>fixed settings)]
  PG --> T[make top<br/>find slow queries]
  C[sql/cases/NN<br/>before · after · setup · teardown] --> B[make bench<br/>15 warm runs each<br/>same rows check]
  PG --> B
  B --> R[results/<br/>timings · plans · costs]
  R --> D[docs/cases/*.md<br/>README table]
  R --> S[make report<br/>web page + PDF]
```

`make bench` removes every fix first, then for each case: times the slow query, saves its `EXPLAIN (ANALYZE, BUFFERS)` plan, applies the fix and times its cost, times the fast query, checks both return identical rows, runs a rolled-back write test, and removes the fix again. So every before/after pair runs on the same data and settings. At the end it applies all six fixes, leaving the database as it would be in production.

## Results

<!-- results:start -->
| # | Dashboard query | Fix | Before | After | Speed-up |
|---|---|---|---:|---:|---:|
| 01 | [Monthly revenue by category](docs/cases/01_monthly_revenue_mv.md) | Materialized view, refreshed concurrently | 383 ms | 0.58 ms | **660x** |
| 02 | [Customer order history drill-down](docs/cases/02_customer_history_index.md) | Composite covering B-tree index (INCLUDE) | 16.3 ms | 0.44 ms | **37x** |
| 03 | [Cohort retention matrix](docs/cases/03_cohort_retention_rewrite.md) | Rewrite: CTEs and a window function instead of correlated subqueries | 7.45 s | 376 ms | **20x** |
| 04 | [Top 5 products per category](docs/cases/04_top_products_window.md) | ROW_NUMBER() window plus a supporting index | 719 ms | 68.7 ms | **10x** |
| 05 | [Late open orders list](docs/cases/05_late_orders_partial_index.md) | Partial index on in-transit orders | 21.9 ms | 0.58 ms | **38x** |
| 06 | [Daily storefront funnel](docs/cases/06_event_funnel_partitioning.md) | Monthly range partitioning plus a BRIN index | 91.7 ms | 31.8 ms | **2.9x** |
<!-- results:end -->

Median of up to 15 warm runs, timed from the client as a dashboard would see it. Each case links to its write-up: the problem, both queries, both plans, the fix, the timings and the trade-off. Hardware and PostgreSQL settings are in [results/machine.md](results/machine.md); compare the ratios rather than the absolute times.

![Data read per page load](docs/images/data_read.png)

### Reading the plan: sequential scan to index-only scan (case 02)

```text
-- Before: three processes scan the whole orders table to find one customer's 44 orders
Parallel Seq Scan on fact_orders (rows=15 loops=3)
  Rows Removed by Filter: 199562        <- each process throws away ~200,000 rows
  Buffers: shared hit=6173              <- every page of the table, on every click

-- After: CREATE INDEX ... (customer_key, order_date DESC, order_id DESC) INCLUDE (status, total_amount)
Index Only Scan using ix_fact_orders_customer_history on fact_orders (rows=44 loops=1)
  Index Cond: (customer_key = 1)        <- jumps straight to this customer, already sorted
  Heap Fetches: 0                       <- every displayed column is in the index
  Buffers: shared hit=4                 <- 4 pages, read from the index alone
```

Full plans for every case are in [results/plans/](results/plans).

## Trade-offs

| Fix | Extra storage | Inserts | Upkeep |
|---|---:|---:|---|
| 01 Materialized view | 32 kB | no change | Refresh after each load ([strategy](docs/refresh_strategy.md)); data is stale until then |
| 02 Covering index | 33.1 MB | +85% | Autovacuum keeps index-only scans working |
| 03 Query rewrite | none | no change | A longer query, kept honest by a same-rows test |
| 04 Date index | 4.1 MB | +38% | None; most date-filtered queries can use it |
| 05 Partial index | 976 kB | +46% | None; delivered orders leave the index |
| 06 Partitions and BRIN | 33.4 MB (wider key) | +11% | Create each month's partition in advance |

The Inserts column times 20,000 new orders (50,000 events for case 06) in a rolled-back transaction, with and without the fix. In production, build indexes with `CREATE INDEX CONCURRENTLY` so new orders are not blocked while they build.

## Tech Stack

| Layer | Tools |
|---|---|
| Database | PostgreSQL 16 in Docker: B-tree, covering, partial and BRIN indexes; materialized views; range partitioning; `pg_stat_statements` |
| SQL | CTEs, window functions (`ROW_NUMBER`, `COUNT(*) OVER`), `EXPLAIN (ANALYZE, BUFFERS)` |
| Data | Synthetic, generated in SQL with `generate_series` and a seeded `random()` |
| Benchmark | Python: psycopg 3, pandas; median and p95 of warm runs |
| Reporting | Plotly, static case study page and PDF (headless Chrome) |
| Quality | pytest: 34 tests (data quality, same-rows checks, harness, results, report), ruff, GitHub Actions |

## How to Run

You need Docker, [uv](https://docs.astral.sh/uv/) and GNU make. On Windows: `winget install ezwinports.make`.

```bash
git clone https://github.com/TRAISA/postgres-query-optimization-lab.git
cd postgres-query-optimization-lab
make setup      # Python 3.11 deps; tuned PostgreSQL 16 on port 5405
make run        # build the data (~15 s), benchmark all six cases (~2 min), rebuild the case study
make test       # 34 tests; builds its own tiny database for the same-rows checks
make top        # slowest queries recorded by pg_stat_statements
make refresh    # refresh the case 01 materialized view without blocking readers
```

`make data` and `make bench` run the two halves of `make run` on their own; `uv run python -m query_lab.bench --case 03` re-runs one case. `make report` rebuilds `site/` (the PDF needs Chrome or Edge).

## Project Structure

```
├── sql/schema/            MapleCart star schema (primary keys only)
├── sql/generate/          seeded data generator, all in SQL
├── sql/cases/NN_name/     before.sql, after.sql, setup.sql (the fix), teardown.sql,
│                          write.sql (write test), maintain.sql (upkeep)
├── src/query_lab/         generate, cases, bench, docs, top_queries, refresh, charts, report
├── results/               benchmark.csv, tradeoffs.csv, machine.md, plans/
├── docs/                  one write-up per case, data dictionary, refresh strategy
├── site/                  public case study: static web page + PDF
├── tests/                 data quality, same-rows checks, harness, results and report tests
└── .github/workflows/     ci.yml
```

## Data Source

Synthetic. `sql/generate/` builds the MapleCart star schema inside PostgreSQL: 150,000 customers, about 600,000 orders with 1.6 million order lines (Jan 2025 to Nov 2026, CAD), and 4 million storefront events, in about 15 seconds. It takes `--seed` (default 42) and `--scale`; CI uses scale 0.01. Growth, a holiday peak, loyal customers, orders still in transit and time-ordered events are built in on purpose and listed in the [data dictionary](docs/data_dictionary.md). No real company, customer or personal data is used.

## What I Would Do Next

- Track the dashboard queries' p95 over time from `pg_stat_statements` and alert when one regresses.
- Automate partition creation (for example with `pg_partman`) and drop partitions past the retention period.
- Replace the hourly materialized view refresh with an incremental summary table if the chart ever needs to be live.

## Author

**Raisa Tarik Tapti** · Business Intelligence Developer · Toronto, ON
[LinkedIn](https://www.linkedin.com/in/raisatariktapti/) · [GitHub](https://github.com/TRAISA)
