# Case 04: Top 5 products per category

**Technique:** ROW_NUMBER() window plus a supporting index  
**Result:** 719 ms → 68.7 ms median (**10x faster**), with the same 30 rows before and after.

## Problem

The 'top sellers' widget uses a correlated LIMIT subquery: for each of the 6 categories it joins all 1.5 million order lines to their orders and products, filters to the last 30 days and keeps the top 5. The same order data is read six times.

```sql
-- Dashboard: top 5 products by revenue in each category, last 30 days.
-- A correlated LIMIT subquery: the order data is read and joined once per category.
SELECT cat.category_name, top.product_key, top.product_name, top.revenue
FROM shop.dim_product_category AS cat
CROSS JOIN LATERAL (
    SELECT p.product_key, p.product_name, SUM(i.line_amount) AS revenue
    FROM shop.fact_order_items AS i
    JOIN shop.fact_orders AS o ON o.order_id = i.order_id
    JOIN shop.dim_product AS p ON p.product_key = i.product_key
    WHERE p.category_key = cat.category_key
      AND o.status <> 'cancelled'
      AND o.order_date BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'
    GROUP BY p.product_key, p.product_name
    ORDER BY revenue DESC, p.product_key
    LIMIT 5
) AS top
ORDER BY cat.category_name, top.revenue DESC, top.product_key;
```

### Plan before

```text
Sort  (cost=306235.56..306235.63 rows=30 width=61) (actual time=1322.553..1322.557 rows=30 loops=1)
  Sort Key: cat.category_name, (sum(i.line_amount)) DESC, p.product_key
  Sort Method: quicksort  Memory: 26kB
  Buffers: shared hit=21996 read=62658
  ->  Nested Loop  (cost=51038.90..306234.82 rows=30 width=61) (actual time=249.352..1322.528 rows=30 loops=1)
        Buffers: shared hit=21996 read=62658
        ->  Seq Scan on dim_product_category cat  (cost=0.00..1.06 rows=6 width=12) (actual time=0.003..0.007 rows=6 loops=1)
              Buffers: shared hit=1
        ->  Limit  (cost=51038.90..51038.91 rows=5 width=53) (actual time=220.415..220.416 rows=5 loops=6)
              Buffers: shared hit=21995 read=62658
              ->  Sort  (cost=51038.90..51039.40 rows=200 width=53) (actual time=220.411..220.412 rows=5 loops=6)
                    Sort Key: (sum(i.line_amount)) DESC, p.product_key
                    Sort Method: top-N heapsort  Memory: 25kB
                    Buffers: shared hit=21995 read=62658
                    ->  HashAggregate  (cost=51033.08..51035.58 rows=200 width=53) (actual time=220.286..220.322 rows=200 loops=6)
                          Group Key: p.product_key
                          Batches: 1  Memory Usage: 160kB
                          Buffers: shared hit=21995 read=62658
                          ->  Hash Join  (cost=17543.56..50882.37 rows=30142 width=27) (actual time=172.566..215.849 rows=30178 loops=6)
                                Hash Cond: (i.product_key = p.product_key)
                                Buffers: shared hit=21995 read=62658
                                ->  Hash Join  (cost=17513.06..50375.45 rows=180853 width=10) (actual time=172.470..204.532 rows=181071 loops=6)
                                      Hash Cond: (i.order_id = o.order_id)
                                      Buffers: shared hit=21917 read=62658
                                      ->  Seq Scan on fact_order_items i  (cost=0.00..28746.49 rows=1567949 width=18) (actual time=0.013..78.601 rows=1567949 loops=6)
                                            Buffers: shared hit=15744 read=62658
                                      ->  Hash  (cost=16649.88..16649.88 rows=69054 width=8) (actual time=56.815..56.816 rows=69252 loops=1)
                                            Buckets: 131072  Batches: 1  Memory Usage: 3730kB
                                            Buffers: shared hit=6173
                                            ->  Seq Scan on fact_orders o  (cost=0.00..16649.88 rows=69054 width=8) (actual time=36.730..45.508 rows=69252 loops=1)
                                                  Filter: ((status <> 'cancelled'::text) AND (order_date >= '2026-11-01'::date) AND (order_date <= '2026-11-30'::date))
                                                  Rows Removed by Filter: 529478
                                                  Buffers: shared hit=6173
                                ->  Hash  (cost=28.00..28.00 rows=200 width=21) (actual time=0.086..0.086 rows=200 loops=6)
                                      Buckets: 1024  Batches: 1  Memory Usage: 19kB
                                      Buffers: shared hit=78
                                      ->  Seq Scan on dim_product p  (cost=0.00..28.00 rows=200 width=21) (actual time=0.003..0.061 rows=200 loops=6)
                                            Filter: (category_key = cat.category_key)
                                            Rows Removed by Filter: 1000
                                            Buffers: shared hit=78
Planning:
  Buffers: shared hit=26
Planning Time: 0.401 ms
Execution Time: 1323.252 ms
```

## Fix

Aggregate the last 30 days of revenue per product once, then rank products inside each category with `ROW_NUMBER() OVER (PARTITION BY category ORDER BY revenue DESC)` and keep ranks 1 to 5. A supporting B-tree index on `fact_orders(order_date)` finds the last 30 days of orders without scanning the table. The order lines are still scanned, but once instead of six times.

```sql
-- Supporting index: the last 30 days of orders become one small index range instead of a
-- full scan. In production, add CONCURRENTLY.
CREATE INDEX ix_fact_orders_order_date ON shop.fact_orders (order_date);
```

The dashboard query after the fix:

```sql
-- One pass: aggregate the last 30 days once, then rank inside each category with ROW_NUMBER().
WITH product_revenue AS (
    SELECT i.product_key, SUM(i.line_amount) AS revenue
    FROM shop.fact_orders AS o
    JOIN shop.fact_order_items AS i ON i.order_id = o.order_id
    WHERE o.status <> 'cancelled'
      AND o.order_date BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'
    GROUP BY i.product_key
),
ranked AS (
    SELECT c.category_name, p.product_key, p.product_name, r.revenue,
           ROW_NUMBER() OVER (PARTITION BY c.category_key
                              ORDER BY r.revenue DESC, p.product_key) AS rank_in_category
    FROM product_revenue AS r
    JOIN shop.dim_product AS p ON p.product_key = r.product_key
    JOIN shop.dim_product_category AS c ON c.category_key = p.category_key
)
SELECT category_name, product_key, product_name, revenue
FROM ranked
WHERE rank_in_category <= 5
ORDER BY category_name, revenue DESC, product_key;
```

### Plan after

```text
Sort  (cost=26066.20..26069.20 rows=1200 width=61) (actual time=102.785..103.464 rows=30 loops=1)
  Sort Key: ranked.category_name, ranked.revenue DESC, ranked.product_key
  Sort Method: quicksort  Memory: 26kB
  Buffers: shared hit=5103 read=8875
  ->  Subquery Scan on ranked  (cost=25546.67..26004.82 rows=1200 width=61) (actual time=101.307..103.434 rows=30 loops=1)
        Buffers: shared hit=5103 read=8875
        ->  WindowAgg  (cost=25546.67..25992.82 rows=1200 width=73) (actual time=101.306..103.429 rows=30 loops=1)
              Run Condition: (row_number() OVER (?) <= 5)
              Buffers: shared hit=5103 read=8875
              ->  Incremental Sort  (cost=25546.67..25968.82 rows=1200 width=65) (actual time=101.293..103.255 rows=1200 loops=1)
                    Sort Key: c.category_key, (sum(i.line_amount)) DESC, p.product_key
                    Presorted Key: c.category_key
                    Full-sort Groups: 6  Sort Method: quicksort  Average Memory: 29kB  Peak Memory: 29kB
                    Pre-sorted Groups: 6  Sort Method: quicksort  Average Memory: 40kB  Peak Memory: 40kB
                    Buffers: shared hit=5103 read=8875
                    ->  Nested Loop  (cost=25465.27..25907.84 rows=1200 width=65) (actual time=97.698..102.466 rows=1200 loops=1)
                          Join Filter: (c.category_key = p.category_key)
                          Rows Removed by Join Filter: 6000
                          Buffers: shared hit=5103 read=8875
                          ->  Index Scan using dim_product_category_pkey on dim_product_category c  (cost=0.13..3.52 rows=6 width=12) (actual time=0.010..0.019 rows=6 loops=1)
                                Buffers: shared hit=2
                          ->  Materialize  (cost=25465.14..25799.32 rows=1200 width=57) (actual time=16.278..16.980 rows=1200 loops=6)
                                Buffers: shared hit=5101 read=8875
                                ->  Hash Join  (cost=25465.14..25793.32 rows=1200 width=57) (actual time=97.662..101.239 rows=1200 loops=1)
                                      Hash Cond: (i.product_key = p.product_key)
                                      Buffers: shared hit=5101 read=8875
                                      ->  Finalize GroupAggregate  (cost=25425.14..25738.16 rows=1200 width=36) (actual time=97.336..100.667 rows=1200 loops=1)
                                            Group Key: i.product_key
                                            Buffers: shared hit=5088 read=8875
                                            ->  Gather Merge  (cost=25425.14..25705.16 rows=2400 width=36) (actual time=97.324..98.641 rows=3600 loops=1)
                                                  Workers Planned: 2
                                                  Workers Launched: 2
                                                  Buffers: shared hit=5088 read=8875
                                                  ->  Sort  (cost=24425.11..24428.11 rows=1200 width=36) (actual time=93.478..93.557 rows=1200 loops=3)
                                                        Sort Key: i.product_key
                                                        Sort Method: quicksort  Memory: 161kB
                                                        Buffers: shared hit=5088 read=8875
                                                        Worker 0:  Sort Method: quicksort  Memory: 161kB
                                                        Worker 1:  Sort Method: quicksort  Memory: 161kB
                                                        ->  Partial HashAggregate  (cost=24348.74..24363.74 rows=1200 width=36) (actual time=92.865..93.148 rows=1200 loops=3)
                                                              Group Key: i.product_key
                                                              Batches: 1  Memory Usage: 577kB
                                                              Buffers: shared hit=5074 read=8875
                                                              Worker 0:  Batches: 1  Memory Usage: 577kB
                                                              Worker 1:  Batches: 1  Memory Usage: 577kB
                                                              ->  Parallel Hash Join  (cost=2642.85..23957.92 rows=78163 width=10) (actual time=66.343..81.586 rows=60357 loops=3)
                                                                    Hash Cond: (i.order_id = o.order_id)
                                                                    Buffers: shared hit=5074 read=8875
                                                                    ->  Parallel Seq Scan on fact_order_items i  (cost=0.00..19600.12 rows=653312 width=18) (actual time=0.030..29.203 rows=522650 loops=3)
                                                                          Buffers: shared hit=4192 read=8875
                                                                    ->  Parallel Hash  (cost=2116.14..2116.14 rows=42137 width=8) (actual time=7.769..7.770 rows=23084 loops=3)
                                                                          Buckets: 131072  Batches: 1  Memory Usage: 3776kB
                                                                          Buffers: shared hit=852
                                                                          ->  Parallel Index Scan using ix_fact_orders_order_date on fact_orders o  (cost=0.42..2116.14 rows=42137 width=8) (actual time=0.020..3.421 rows=23084 loops=3)
                                                                                Index Cond: ((order_date >= '2026-11-01'::date) AND (order_date <= '2026-11-30'::date))
                                                                                Filter: (status <> 'cancelled'::text)
                                                                                Rows Removed by Filter: 716
                                                                                Buffers: shared hit=852
                                      ->  Hash  (cost=25.00..25.00 rows=1200 width=25) (actual time=0.313..0.314 rows=1200 loops=1)
                                            Buckets: 2048  Batches: 1  Memory Usage: 86kB
                                            Buffers: shared hit=13
                                            ->  Seq Scan on dim_product p  (cost=0.00..25.00 rows=1200 width=25) (actual time=0.006..0.106 rows=1200 loops=1)
                                                  Buffers: shared hit=13
Planning:
  Buffers: shared hit=29
Planning Time: 0.689 ms
Execution Time: 103.799 ms
```

## Timing

| | Runs | Median | p95 |
|---|---:|---:|---:|
| Before | 15 | 719 ms | 821 ms |
| After | 15 | 68.7 ms | 73.7 ms |

## Trade-off

The rewrite is free. The date index costs disk space and some time on every insert (see the write test), but most date-filtered dashboard queries can use it, so it pays for itself beyond this one widget.

| Cost of the fix | Measured |
|---|---|
| Build time (`setup.sql`) | 110 ms |
| Extra storage | 4.1 MB |
| Insert 20,000 new orders | 44.1 ms before, 60.7 ms after (+38%) |

_Measured by `make bench` on the machine described in [results/machine.md](../../results/machine.md)._
