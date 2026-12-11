# Case 03: Cohort retention matrix

**Technique:** Rewrite: CTEs and a window function instead of correlated subqueries  
**Result:** 7.45 s → 376 ms median (**20x faster**), with the same 63 rows before and after.

## Problem

The retention heatmap was written the obvious way: one correlated subquery for each cell's cohort size and another for its active customers. PostgreSQL runs them once per cell, so the orders table is scanned about 60 times per page load.

```sql
-- Dashboard: cohort retention matrix for the last 12 signup cohorts, months 0 to 6.
-- Written the obvious way: two correlated subqueries per cell, so the orders table is
-- read again for every one of the ~60 cells.
SELECT c.cohort_month,
       m.month_number,
       (SELECT COUNT(*)
          FROM shop.dim_customer AS x
         WHERE x.cohort_month = c.cohort_month) AS cohort_size,
       (SELECT COUNT(DISTINCT o.customer_key)
          FROM shop.fact_orders AS o
          JOIN shop.dim_customer AS x ON x.customer_key = o.customer_key
         WHERE x.cohort_month = c.cohort_month
           AND o.status <> 'cancelled'
           AND o.order_date >= c.cohort_month + MAKE_INTERVAL(months => m.month_number)
           AND o.order_date < c.cohort_month + MAKE_INTERVAL(months => m.month_number + 1)
       ) AS active_customers
FROM (SELECT DISTINCT cohort_month
        FROM shop.dim_customer
       WHERE cohort_month >= DATE '2025-12-01') AS c
CROSS JOIN GENERATE_SERIES(0, 6) AS m(month_number)
WHERE c.cohort_month + MAKE_INTERVAL(months => m.month_number) <= DATE '2026-11-01'
ORDER BY c.cohort_month, m.month_number;
```

### Plan before

```text
Incremental Sort  (cost=79239.48..1601677.40 rows=54 width=24) (actual time=4370.174..8061.588 rows=63 loops=1)
  Sort Key: dim_customer.cohort_month, m.month_number
  Presorted Key: dim_customer.cohort_month
  Full-sort Groups: 2  Sort Method: quicksort  Average Memory: 26kB  Peak Memory: 26kB
  Buffers: shared hit=10161007
  ->  Nested Loop  (cost=10037.81..1601675.93 rows=54 width=24) (actual time=155.107..8061.485 rows=63 loops=1)
        Join Filter: ((dim_customer.cohort_month + make_interval(0, m.month_number, 0, 0, 0, 0, '0'::double precision)) <= '2026-11-01'::date)
        Rows Removed by Join Filter: 21
        Buffers: shared hit=10161007
        ->  Unique  (cost=10037.80..10484.78 rows=23 width=4) (actual time=13.737..20.404 rows=12 loops=1)
              Buffers: shared hit=811
              ->  Sort  (cost=10037.80..10261.29 rows=89395 width=4) (actual time=13.734..16.865 rows=89277 loops=1)
                    Sort Key: dim_customer.cohort_month
                    Sort Method: quicksort  Memory: 3073kB
                    Buffers: shared hit=811
                    ->  Seq Scan on dim_customer  (cost=0.00..2686.00 rows=89395 width=4) (actual time=0.003..7.920 rows=89277 loops=1)
                          Filter: (cohort_month >= '2025-12-01'::date)
                          Rows Removed by Filter: 60723
                          Buffers: shared hit=811
        ->  Function Scan on generate_series m  (cost=0.00..0.07 rows=7 width=4) (actual time=0.001..0.005 rows=7 loops=12)
        SubPlan 1
          ->  Aggregate  (cost=2702.30..2702.32 rows=1 width=8) (actual time=6.010..6.010 rows=1 loops=63)
                Buffers: shared hit=51093
                ->  Seq Scan on dim_customer x  (cost=0.00..2686.00 rows=6522 width=0) (actual time=0.003..5.702 rows=7302 loops=63)
                      Filter: (cohort_month = dim_customer.cohort_month)
                      Rows Removed by Filter: 142698
                      Buffers: shared hit=51093
        SubPlan 2
          ->  Aggregate  (cost=26764.10..26764.11 rows=1 width=8) (actual time=121.612..121.613 rows=1 loops=63)
                Buffers: shared hit=10109103
                ->  Sort  (cost=26763.47..26763.78 rows=126 width=4) (actual time=121.140..121.316 rows=5194 loops=63)
                      Sort Key: o.customer_key
                      Sort Method: quicksort  Memory: 1537kB
                      Buffers: shared hit=10109103
                      ->  Nested Loop  (cost=0.42..26759.07 rows=126 width=4) (actual time=39.171..120.442 rows=5194 loops=63)
                            Buffers: shared hit=10109103
                            ->  Seq Scan on fact_orders o  (cost=0.00..24133.37 rows=2905 width=4) (actual time=39.124..75.448 rows=38572 loops=63)
                                  Filter: ((status <> 'cancelled'::text) AND (order_date >= (dim_customer.cohort_month + make_interval(0, m.month_number, 0, 0, 0, 0, '0'::double precision))) AND (order_date < (dim_customer.cohort_month + make_interval(0, (m.month_number + 1), 0, 0, 0, 0, '0'::double precision))))
                                  Rows Removed by Filter: 560158
                                  Buffers: shared hit=388899
                            ->  Index Scan using dim_customer_pkey on dim_customer x_1  (cost=0.42..0.90 rows=1 width=4) (actual time=0.001..0.001 rows=0 loops=2430051)
                                  Index Cond: (customer_key = o.customer_key)
                                  Filter: (cohort_month = dim_customer.cohort_month)
                                  Rows Removed by Filter: 1
                                  Buffers: shared hit=9720204
Planning:
  Buffers: shared hit=8
Planning Time: 0.264 ms
Execution Time: 8061.899 ms
```

## Fix

Read the orders once. A `customers` CTE tags each customer with their cohort and gets the cohort size from `COUNT(*) OVER (PARTITION BY cohort_month)`, an `activity` CTE lists each customer's active months (only the 7 months the matrix shows), and a `grid` CTE lists every cell so empty cells still show 0. A single GROUP BY then fills the matrix.

```sql
-- A pure rewrite: no new database objects.
```

The dashboard query after the fix:

```sql
-- Same matrix in one pass over the orders, using CTEs and a window function.
WITH customers AS (            -- cohort size comes from a window, not a subquery per cell
    SELECT customer_key,
           cohort_month,
           COUNT(*) OVER (PARTITION BY cohort_month) AS cohort_size
    FROM shop.dim_customer
    WHERE cohort_month >= DATE '2025-12-01'
),
activity AS (                  -- one row per customer and month in which they ordered
    SELECT DISTINCT
           c.cohort_month,
           c.customer_key,
           DATE_TRUNC('month', o.order_date)::DATE AS active_month
    FROM customers AS c
    JOIN shop.fact_orders AS o ON o.customer_key = c.customer_key
    WHERE o.status <> 'cancelled'
      AND o.order_date >= DATE '2025-12-01'
      AND o.order_date < c.cohort_month + INTERVAL '7 months'   -- months 0 to 6 only
),
grid AS (                      -- every cell, so cells with no active customers show 0
    SELECT k.cohort_month, k.cohort_size, m.month_number,
           (k.cohort_month + MAKE_INTERVAL(months => m.month_number))::DATE AS active_month
    FROM (SELECT DISTINCT cohort_month, cohort_size FROM customers) AS k
    CROSS JOIN GENERATE_SERIES(0, 6) AS m(month_number)
    WHERE k.cohort_month + MAKE_INTERVAL(months => m.month_number) <= DATE '2026-11-01'
)
SELECT g.cohort_month,
       g.month_number,
       g.cohort_size,
       COUNT(a.customer_key) AS active_customers
FROM grid AS g
LEFT JOIN activity AS a
       ON a.cohort_month = g.cohort_month
      AND a.active_month = g.active_month
GROUP BY g.cohort_month, g.month_number, g.cohort_size
ORDER BY g.cohort_month, g.month_number;
```

### Plan after

```text
Sort  (cost=60772.52..60788.17 rows=6258 width=24) (actual time=468.002..468.012 rows=63 loops=1)
  Sort Key: customers.cohort_month, m.month_number
  Sort Method: quicksort  Memory: 27kB
  Buffers: shared hit=6984
  CTE customers
    ->  WindowAgg  (cost=10037.80..11602.22 rows=89395 width=16) (actual time=20.137..39.065 rows=89277 loops=1)
          Buffers: shared hit=811
          ->  Sort  (cost=10037.80..10261.29 rows=89395 width=8) (actual time=18.225..23.057 rows=89277 loops=1)
                Sort Key: dim_customer.cohort_month
                Sort Method: quicksort  Memory: 5862kB
                Buffers: shared hit=811
                ->  Seq Scan on dim_customer  (cost=0.00..2686.00 rows=89395 width=8) (actual time=0.009..8.575 rows=89277 loops=1)
                      Filter: (cohort_month >= '2025-12-01'::date)
                      Rows Removed by Filter: 60723
                      Buffers: shared hit=811
  ->  HashAggregate  (cost=48713.11..48775.69 rows=6258 width=24) (actual time=467.954..467.983 rows=63 loops=1)
        Group Key: customers.cohort_month, m.month_number, customers.cohort_size
        Batches: 1  Memory Usage: 217kB
        Buffers: shared hit=6984
        ->  Merge Left Join  (cost=45787.18..48177.25 rows=53586 width=20) (actual time=414.192..446.910 rows=196497 loops=1)
              Merge Cond: ((customers.cohort_month = a.cohort_month) AND ((((customers.cohort_month + make_interval(0, m.month_number, 0, 0, 0, 0, '0'::double precision)))::date) = a.active_month))
              Buffers: shared hit=6984
              ->  Sort  (cost=5094.84..5146.99 rows=20860 width=16) (actual time=58.239..58.253 rows=63 loops=1)
                    Sort Key: customers.cohort_month, (((customers.cohort_month + make_interval(0, m.month_number, 0, 0, 0, 0, '0'::double precision)))::date)
                    Sort Method: quicksort  Memory: 27kB
                    Buffers: shared hit=811
                    ->  Nested Loop  (cost=2234.88..3598.30 rows=20860 width=16) (actual time=58.167..58.222 rows=63 loops=1)
                          Join Filter: ((customers.cohort_month + make_interval(0, m.month_number, 0, 0, 0, 0, '0'::double precision)) <= '2026-11-01'::date)
                          Rows Removed by Join Filter: 21
                          Buffers: shared hit=811
                          ->  Function Scan on generate_series m  (cost=0.00..0.07 rows=7 width=4) (actual time=0.006..0.008 rows=7 loops=1)
                          ->  Materialize  (cost=2234.88..2368.97 rows=8940 width=12) (actual time=8.308..8.313 rows=12 loops=7)
                                Buffers: shared hit=811
                                ->  HashAggregate  (cost=2234.88..2324.28 rows=8940 width=12) (actual time=58.150..58.181 rows=12 loops=1)
                                      Group Key: customers.cohort_month, customers.cohort_size
                                      Batches: 1  Memory Usage: 409kB
                                      Buffers: shared hit=811
                                      ->  CTE Scan on customers  (cost=0.00..1787.90 rows=89395 width=12) (actual time=20.139..50.961 rows=89277 loops=1)
                                            Buffers: shared hit=811
              ->  Sort  (cost=40692.34..40949.23 rows=102754 width=12) (actual time=355.945..369.479 rows=196497 loops=1)
                    Sort Key: a.cohort_month, a.active_month
                    Sort Method: quicksort  Memory: 13820kB
                    Buffers: shared hit=6173
                    ->  Subquery Scan on a  (cost=29312.93..32138.67 rows=102754 width=12) (actual time=295.933..325.084 rows=196497 loops=1)
                          Buffers: shared hit=6173
                          ->  HashAggregate  (cost=29312.93..31111.13 rows=102754 width=12) (actual time=295.931..313.253 rows=196497 loops=1)
                                Group Key: c.cohort_month, c.customer_key, (date_trunc('month'::text, (o.order_date)::timestamp with time zone))::date
                                Batches: 1  Memory Usage: 14353kB
                                Buffers: shared hit=6173
                                ->  Hash Join  (cost=20577.57..28542.28 rows=102754 width=12) (actual time=112.977..235.235 rows=327239 loops=1)
                                      Hash Cond: (c.customer_key = o.customer_key)
                                      Join Filter: (o.order_date < (c.cohort_month + '7 mons'::interval))
                                      Rows Removed by Join Filter: 17936
                                      Buffers: shared hit=6173
                                      ->  CTE Scan on customers c  (cost=0.00..1787.90 rows=89395 width=8) (actual time=0.000..5.522 rows=89277 loops=1)
                                      ->  Hash  (cost=15153.18..15153.18 rows=433951 width=8) (actual time=111.316..111.317 rows=432467 loops=1)
                                            Buckets: 524288  Batches: 1  Memory Usage: 20990kB
                                            Buffers: shared hit=6173
                                            ->  Seq Scan on fact_orders o  (cost=0.00..15153.18 rows=433951 width=8) (actual time=9.264..52.968 rows=432467 loops=1)
                                                  Filter: ((status <> 'cancelled'::text) AND (order_date >= '2025-12-01'::date))
                                                  Rows Removed by Filter: 166263
                                                  Buffers: shared hit=6173
Planning Time: 0.224 ms
Execution Time: 473.205 ms
```

## Timing

| | Runs | Median | p95 |
|---|---:|---:|---:|
| Before | 5 | 7.45 s | 7.52 s |
| After | 15 | 376 ms | 430 ms |

## Trade-off

No storage or write cost: the database is unchanged. The cost is in maintenance: the rewrite is longer than the naive version, so it is kept in version control with a test that checks it returns exactly the same matrix.

| Cost of the fix | Measured |
|---|---|
| New database objects | none |

_Measured by `make bench` on the machine described in [results/machine.md](../../results/machine.md)._
