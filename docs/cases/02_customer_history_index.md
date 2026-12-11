# Case 02: Customer order history drill-down

**Technique:** Composite covering B-tree index (INCLUDE)  
**Result:** 16.3 ms → 0.44 ms median (**37x faster**), with the same 44 rows before and after.

## Problem

Clicking a customer opens their newest 50 orders. With no index on `customer_key`, PostgreSQL scans all ~600,000 orders and sorts the matches, so the drill-down gets slower as the business grows, even for a customer with a handful of orders.

```sql
-- Dashboard: order history drill-down for one customer (newest 50 orders).
-- No index on customer_key, so every click scans all ~600,000 orders.
SELECT order_id, order_date, status, total_amount
FROM shop.fact_orders
WHERE customer_key = 1
ORDER BY order_date DESC, order_id DESC
LIMIT 50;
```

### Plan before

```text
Limit  (cost=10291.42..10291.89 rows=4 width=27) (actual time=13.063..17.120 rows=44 loops=1)
  Buffers: shared hit=6301
  ->  Gather Merge  (cost=10291.42..10291.89 rows=4 width=27) (actual time=13.061..17.114 rows=44 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=6301
        ->  Sort  (cost=9291.40..9291.40 rows=2 width=27) (actual time=10.241..10.243 rows=15 loops=3)
              Sort Key: order_date DESC, order_id DESC
              Sort Method: quicksort  Memory: 26kB
              Buffers: shared hit=6301
              Worker 0:  Sort Method: quicksort  Memory: 25kB
              Worker 1:  Sort Method: quicksort  Memory: 25kB
              ->  Parallel Seq Scan on fact_orders  (cost=0.00..9291.39 rows=2 width=27) (actual time=4.750..9.942 rows=15 loops=3)
                    Filter: (customer_key = 1)
                    Rows Removed by Filter: 199562
                    Buffers: shared hit=6173
Planning Time: 0.064 ms
Execution Time: 17.175 ms
```

## Fix

A B-tree index on (customer_key, order_date DESC, order_id DESC) matches the query's filter and sort order, so the rows come out of the index already sorted and the scan stops after 50. `INCLUDE (status, total_amount)` stores the displayed columns in the index, so the query never visits the table (an index-only scan).

```sql
-- Composite B-tree index in the query's filter and sort order. INCLUDE stores the displayed
-- columns in the index too, so PostgreSQL answers from the index alone (an index-only scan).
-- In production, add CONCURRENTLY so the build does not block new orders.
CREATE INDEX ix_fact_orders_customer_history
    ON shop.fact_orders (customer_key, order_date DESC, order_id DESC)
    INCLUDE (status, total_amount);
```

### Plan after

```text
Limit  (cost=0.42..1.61 rows=5 width=27) (actual time=0.024..0.029 rows=44 loops=1)
  Buffers: shared hit=4
  ->  Index Only Scan using ix_fact_orders_customer_history on fact_orders  (cost=0.42..1.61 rows=5 width=27) (actual time=0.023..0.027 rows=44 loops=1)
        Index Cond: (customer_key = 1)
        Heap Fetches: 0
        Buffers: shared hit=4
Planning Time: 0.034 ms
Execution Time: 0.053 ms
```

## Timing

| | Runs | Median | p95 |
|---|---:|---:|---:|
| Before | 15 | 16.3 ms | 17.9 ms |
| After | 15 | 0.44 ms | 0.65 ms |

## Trade-off

The index takes disk space, and every new order now updates it as well as the table, so inserts get slower; the write test below measures by how much. A wide covering index costs more here than a plain one would. Index-only scans also rely on regular VACUUM to keep the visibility map current, which autovacuum handles.

| Cost of the fix | Measured |
|---|---|
| Build time (`setup.sql`) | 259 ms |
| Extra storage | 33.1 MB |
| Insert 20,000 new orders | 47.2 ms before, 87.3 ms after (+85%) |

_Measured by `make bench` on the machine described in [results/machine.md](../../results/machine.md)._
