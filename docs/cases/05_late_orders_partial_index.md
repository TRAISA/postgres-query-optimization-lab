# Case 05: Late open orders list

**Technique:** Partial index on in-transit orders  
**Result:** 21.9 ms → 0.58 ms median (**38x faster**), with the same 200 rows before and after.

## Problem

The operations page lists in-transit orders that are past their estimated delivery date. Only about 5% of orders are in transit at any time, but with no suitable index every load scans the whole orders table and sorts the matches.

```sql
-- Dashboard: open orders past their estimated delivery date (the 200 most overdue).
-- Only a few percent of orders are still in transit, but every load scans all of them.
SELECT order_id,
       customer_key,
       order_date,
       estimated_delivery_date,
       DATE '2026-11-30' - estimated_delivery_date AS days_late,
       total_amount
FROM shop.fact_orders
WHERE status = 'shipped'
  AND estimated_delivery_date < DATE '2026-11-30'
ORDER BY estimated_delivery_date, order_id
LIMIT 200;
```

### Plan before

```text
Limit  (cost=11478.67..11502.00 rows=200 width=30) (actual time=19.034..22.474 rows=200 loops=1)
  Buffers: shared hit=6303
  ->  Gather Merge  (cost=11478.67..14356.80 rows=24668 width=30) (actual time=19.032..22.457 rows=200 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=6303
        ->  Sort  (cost=10478.65..10509.48 rows=12334 width=30) (actual time=15.926..15.932 rows=134 loops=3)
              Sort Key: estimated_delivery_date, order_id
              Sort Method: top-N heapsort  Memory: 39kB
              Buffers: shared hit=6303
              Worker 0:  Sort Method: top-N heapsort  Memory: 39kB
              Worker 1:  Sort Method: top-N heapsort  Memory: 39kB
              ->  Parallel Seq Scan on fact_orders  (cost=0.00..9945.58 rows=12334 width=30) (actual time=14.079..15.222 rows=3035 loops=3)
                    Filter: ((estimated_delivery_date < '2026-11-30'::date) AND (status = 'shipped'::text))
                    Rows Removed by Filter: 196542
                    Buffers: shared hit=6173
Planning Time: 0.073 ms
Execution Time: 22.526 ms
```

## Fix

A partial index on (estimated_delivery_date, order_id) `WHERE status = 'shipped'` holds only in-transit orders, already in the list's sort order. Delivered orders drop out of it, so it stays small however large the table grows.

```sql
-- Partial index: only rows WHERE status = 'shipped' (orders still in transit) are indexed.
-- Delivered orders leave the index, so it stays small however large the table grows.
-- In production, add CONCURRENTLY.
CREATE INDEX ix_fact_orders_in_transit_eta
    ON shop.fact_orders (estimated_delivery_date, order_id)
    WHERE status = 'shipped';
```

### Plan after

```text
Limit  (cost=0.29..26.39 rows=200 width=30) (actual time=0.012..0.038 rows=200 loops=1)
  Buffers: shared hit=6
  ->  Index Scan using ix_fact_orders_in_transit_eta on fact_orders  (cost=0.29..3863.45 rows=29605 width=30) (actual time=0.012..0.029 rows=200 loops=1)
        Index Cond: (estimated_delivery_date < '2026-11-30'::date)
        Buffers: shared hit=6
Planning Time: 0.045 ms
Execution Time: 0.058 ms
```

## Timing

| | Runs | Median | p95 |
|---|---:|---:|---:|
| Before | 15 | 21.9 ms | 24.9 ms |
| After | 15 | 0.58 ms | 0.82 ms |

## Trade-off

The index is a fraction of the size of a full one, but new orders arrive in transit, so each insert still updates it (see the write test). It only helps queries whose WHERE clause matches `status = 'shipped'`; the planner ignores it for anything else.

| Cost of the fix | Measured |
|---|---|
| Build time (`setup.sql`) | 70.5 ms |
| Extra storage | 976 kB |
| Insert 20,000 new orders | 42.3 ms before, 61.6 ms after (+46%) |

_Measured by `make bench` on the machine described in [results/machine.md](../../results/machine.md)._
