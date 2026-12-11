# How to explain this project

Notes for Raisa. Lead with the outcome: every client-facing dashboard query went from up to
7.4 seconds to under 400 ms, and the numbers on the dashboards did not change.

- **Problem.** Client dashboards get slow as data grows, and "add an index" is not always the
  answer. This mirrors the reporting-module tuning I do at Kolom.AI. Here it runs on a synthetic
  MapleCart warehouse: 600,000 orders, 1.6 million order lines and 4 million web events,
  generated inside PostgreSQL so anyone can rebuild it in 15 seconds.

- **Approach.** I found the slow queries with `pg_stat_statements`, then read
  `EXPLAIN (ANALYZE, BUFFERS)` for each one to see where the time and the page reads went. Each
  case got the fix its plan pointed to: a materialized view for a heavy aggregate, a covering
  index for a drill-down, a partial index for a small "open orders" subset, rewrites of
  correlated subqueries into CTEs and window functions, and monthly partitions with a BRIN index
  for the event log. A harness applies one fix at a time, takes the median of 15 warm runs, and
  stops if the fast query returns different rows from the slow one.

- **Key decision.** I measured the cost of every fix, not just the gain: extra storage, build
  time, how much slower inserts get, and upkeep such as the view refresh. The covering index is
  37x faster for reads but makes inserts 85% slower, which matters on a busy orders table. Being
  able to say that is what makes a recommendation trustworthy.

- **Result.** 8.7 seconds across the six pages became 0.48 seconds, a median 28x speed-up. The
  cohort matrix touched 77.5 GB of cached pages per load because it re-read the same tables for
  each of 63 cells; the rewrite reads 55 MB. Partitioning gained least (2.9x), and I can explain
  why: a 14-day window still reads 80,000 events. Its value is that the query stops slowing
  down as history grows.

- **What I'd improve.** Track query p95 over time and alert on regressions, automate partition
  management with `pg_partman`, and test the fixes under concurrent load, not just one query
  at a time.
