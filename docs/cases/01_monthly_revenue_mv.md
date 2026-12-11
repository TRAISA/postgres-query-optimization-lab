# Case 01: Monthly revenue by category

**Technique:** Materialized view, refreshed concurrently  
**Result:** 383 ms → 0.58 ms median (**660x faster**), with the same 138 rows before and after.

## Problem

The overview page's trend chart joins every order line to its order, date, product and category, then aggregates them, on every page load. The answer only changes when new orders arrive, yet the database recomputes it for every viewer.

```sql
-- Dashboard: monthly revenue by product category (the trend chart on the overview page).
-- Every page load joins and aggregates all 1.5 million order lines again.
SELECT d.month_start,
       c.category_name,
       SUM(i.line_amount) AS revenue,
       SUM(i.quantity) AS units
FROM shop.fact_order_items AS i
JOIN shop.fact_orders AS o ON o.order_id = i.order_id
JOIN shop.dim_date AS d ON d.full_date = o.order_date
JOIN shop.dim_product AS p ON p.product_key = i.product_key
JOIN shop.dim_product_category AS c ON c.category_key = p.category_key
WHERE o.status <> 'cancelled'
GROUP BY d.month_start, c.category_name
ORDER BY d.month_start, c.category_name;
```

### Plan before

```text
Finalize GroupAggregate  (cost=52256.09..52295.09 rows=144 width=52) (actual time=499.911..505.703 rows=138 loops=1)
  Group Key: d.month_start, c.category_name
  Buffers: shared hit=7958 read=11435
  ->  Gather Merge  (cost=52256.09..52289.69 rows=288 width=52) (actual time=499.899..505.483 rows=414 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=7958 read=11435
        ->  Sort  (cost=51256.06..51256.42 rows=144 width=52) (actual time=496.303..496.313 rows=138 loops=3)
              Sort Key: d.month_start, c.category_name
              Sort Method: quicksort  Memory: 40kB
              Buffers: shared hit=7958 read=11435
              Worker 0:  Sort Method: quicksort  Memory: 40kB
              Worker 1:  Sort Method: quicksort  Memory: 40kB
              ->  Partial HashAggregate  (cost=51249.10..51250.90 rows=144 width=52) (actual time=496.151..496.191 rows=138 loops=3)
                    Group Key: d.month_start, c.category_name
                    Batches: 1  Memory Usage: 96kB
                    Buffers: shared hit=7926 read=11435
                    Worker 0:  Batches: 1  Memory Usage: 96kB
                    Worker 1:  Batches: 1  Memory Usage: 96kB
                    ->  Hash Join  (cost=15708.49..44909.58 rows=633952 width=22) (actual time=90.287..390.208 rows=507043 loops=3)
                          Hash Cond: (p.category_key = c.category_key)
                          Buffers: shared hit=7926 read=11435
                          ->  Hash Join  (cost=15707.36..42068.87 rows=633952 width=18) (actual time=90.228..328.775 rows=507043 loops=3)
                                Hash Cond: (i.product_key = p.product_key)
                                Buffers: shared hit=7895 read=11435
                                ->  Parallel Hash Join  (cost=15667.36..40358.87 rows=633952 width=18) (actual time=90.017..258.455 rows=507043 loops=3)
                                      Hash Cond: (i.order_id = o.order_id)
                                      Buffers: shared hit=7856 read=11435
                                      ->  Parallel Seq Scan on fact_order_items i  (cost=0.00..19600.12 rows=653312 width=22) (actual time=0.039..36.170 rows=522650 loops=3)
                                            Buffers: shared hit=1632 read=11435
                                      ->  Parallel Hash  (cost=12641.38..12641.38 rows=242078 width=12) (actual time=88.293..88.295 rows=193595 loops=3)
                                            Buckets: 1048576  Batches: 1  Memory Usage: 35488kB
                                            Buffers: shared hit=6194
                                            ->  Hash Join  (cost=21.43..12641.38 rows=242078 width=12) (actual time=0.145..45.805 rows=193595 loops=3)
                                                  Hash Cond: (o.order_date = d.full_date)
                                                  Buffers: shared hit=6194
                                                  ->  Parallel Seq Scan on fact_orders o  (cost=0.00..9291.39 rows=242078 width=12) (actual time=0.004..20.924 rows=193595 loops=3)
                                                        Filter: (status <> 'cancelled'::text)
                                                        Rows Removed by Filter: 5982
                                                        Buffers: shared hit=6173
                                                  ->  Hash  (cost=12.30..12.30 rows=730 width=8) (actual time=0.116..0.117 rows=730 loops=3)
                                                        Buckets: 1024  Batches: 1  Memory Usage: 37kB
                                                        Buffers: shared hit=15
                                                        ->  Seq Scan on dim_date d  (cost=0.00..12.30 rows=730 width=8) (actual time=0.004..0.047 rows=730 loops=3)
                                                              Buffers: shared hit=15
                                ->  Hash  (cost=25.00..25.00 rows=1200 width=8) (actual time=0.198..0.199 rows=1200 loops=3)
                                      Buckets: 2048  Batches: 1  Memory Usage: 63kB
                                      Buffers: shared hit=39
                                      ->  Seq Scan on dim_product p  (cost=0.00..25.00 rows=1200 width=8) (actual time=0.003..0.085 rows=1200 loops=3)
                                            Buffers: shared hit=39
                          ->  Hash  (cost=1.06..1.06 rows=6 width=12) (actual time=0.015..0.015 rows=6 loops=3)
                                Buckets: 1024  Batches: 1  Memory Usage: 9kB
                                Buffers: shared hit=3
                                ->  Seq Scan on dim_product_category c  (cost=0.00..1.06 rows=6 width=12) (actual time=0.008..0.009 rows=6 loops=3)
                                      Buffers: shared hit=3
Planning:
  Buffers: shared hit=27
Planning Time: 0.579 ms
Execution Time: 505.896 ms
```

## Fix

Compute the chart's numbers once, in a materialized view of about 140 rows (23 months x 6 categories), and point the dashboard at it. A unique index on (month_start, category_name) allows `REFRESH MATERIALIZED VIEW CONCURRENTLY`, which rebuilds the view without blocking dashboards that are reading it.

```sql
-- Pre-compute the chart's numbers once, in a materialized view.
CREATE MATERIALIZED VIEW shop.mv_monthly_category_revenue AS
SELECT d.month_start,
       c.category_name,
       SUM(i.line_amount) AS revenue,
       SUM(i.quantity) AS units
FROM shop.fact_order_items AS i
JOIN shop.fact_orders AS o ON o.order_id = i.order_id
JOIN shop.dim_date AS d ON d.full_date = o.order_date
JOIN shop.dim_product AS p ON p.product_key = i.product_key
JOIN shop.dim_product_category AS c ON c.category_key = p.category_key
WHERE o.status <> 'cancelled'
GROUP BY d.month_start, c.category_name;

-- A unique index lets REFRESH MATERIALIZED VIEW CONCURRENTLY swap in new numbers
-- without blocking dashboards that are reading the view.
CREATE UNIQUE INDEX ux_mv_monthly_category_revenue
    ON shop.mv_monthly_category_revenue (month_start, category_name);
ANALYZE shop.mv_monthly_category_revenue;
```

The dashboard query after the fix:

```sql
-- The page now reads about 140 pre-computed rows.
SELECT month_start, category_name, revenue, units
FROM shop.mv_monthly_category_revenue
ORDER BY month_start, category_name;
```

### Plan after

```text
Index Scan using ux_mv_monthly_category_revenue on mv_monthly_category_revenue  (cost=0.14..6.56 rows=138 width=28) (actual time=0.009..0.017 rows=138 loops=1)
  Buffers: shared hit=3
Planning Time: 0.020 ms
Execution Time: 0.036 ms
```

## Timing

| | Runs | Median | p95 |
|---|---:|---:|---:|
| Before | 15 | 383 ms | 426 ms |
| After | 15 | 0.58 ms | 0.91 ms |

## Trade-off

The numbers are only as fresh as the last refresh, and each refresh costs about as much as one run of the old query. For a monthly trend chart, a refresh every hour (or after each nightly load) is plenty; see `docs/refresh_strategy.md`. Inserts are not slowed down, because the view is not maintained row by row.

| Cost of the fix | Measured |
|---|---|
| Build time (`setup.sql`) | 371 ms |
| Extra storage | 32 kB |
| Refresh (`maintain.sql`) | 380 ms |

_Measured by `make bench` on the machine described in [results/machine.md](../../results/machine.md)._
