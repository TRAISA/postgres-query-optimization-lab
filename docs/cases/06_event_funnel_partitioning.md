# Case 06: Daily storefront funnel

**Technique:** Monthly range partitioning plus a BRIN index  
**Result:** 91.7 ms → 31.8 ms median (**2.9x faster**), with the same 14 rows before and after.

## Problem

The marketing page shows the daily funnel (page views to purchases) for the last 14 days. `web_events` is one 4-million-row table, so every load scans 23 months of events to use two weeks. The query gets slower every month as history piles up.

```sql
-- Dashboard: daily storefront funnel for the last 14 days.
-- web_events is one 4-million-row table, so every load scans 23 months of events to use 2 weeks.
SELECT event_time::DATE AS day,
       COUNT(*) FILTER (WHERE event_type = 'page_view') AS page_views,
       COUNT(*) FILTER (WHERE event_type = 'product_view') AS product_views,
       COUNT(*) FILTER (WHERE event_type = 'add_to_cart') AS add_to_carts,
       COUNT(*) FILTER (WHERE event_type = 'checkout') AS checkouts,
       COUNT(*) FILTER (WHERE event_type = 'purchase') AS purchases
FROM shop.web_events
WHERE event_time >= TIMESTAMP '2026-11-17'
  AND event_time < TIMESTAMP '2026-12-01'
GROUP BY event_time::DATE
ORDER BY day;
```

### Plan before

```text
Finalize GroupAggregate  (cost=63469.51..74426.73 rows=78889 width=44) (actual time=96.637..102.236 rows=14 loops=1)
  Group Key: ((event_time)::date)
  Buffers: shared hit=1650 read=33386
  ->  Gather Merge  (cost=63469.51..72454.51 rows=65740 width=44) (actual time=96.438..102.207 rows=42 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=1650 read=33386
        ->  Partial GroupAggregate  (cost=62469.49..63866.46 rows=32870 width=44) (actual time=85.932..92.408 rows=14 loops=3)
              Group Key: ((event_time)::date)
              Buffers: shared hit=1650 read=33386
              ->  Sort  (cost=62469.49..62551.66 rows=32870 width=14) (actual time=85.403..86.771 rows=26705 loops=3)
                    Sort Key: ((event_time)::date)
                    Sort Method: quicksort  Memory: 1842kB
                    Buffers: shared hit=1650 read=33386
                    Worker 0:  Sort Method: quicksort  Memory: 1857kB
                    Worker 1:  Sort Method: quicksort  Memory: 1861kB
                    ->  Parallel Seq Scan on web_events  (cost=0.00..60003.50 rows=32870 width=14) (actual time=76.393..80.448 rows=26705 loops=3)
                          Filter: ((event_time >= '2026-11-17 00:00:00'::timestamp without time zone) AND (event_time < '2026-12-01 00:00:00'::timestamp without time zone))
                          Rows Removed by Filter: 1306628
                          Buffers: shared hit=1536 read=33386
Planning Time: 0.094 ms
Execution Time: 102.487 ms
```

## Fix

Store events in one partition per month. The query does not change: PostgreSQL skips every partition outside the date range (partition pruning) and reads only November. Events arrive in time order, so a BRIN index on `event_time`, which keeps one tiny summary per block range, then skips the first half of November too.

```sql
-- Move web_events into a table partitioned by month. Runs as one transaction.
ALTER TABLE shop.web_events RENAME TO web_events_unpartitioned;
ALTER INDEX shop.web_events_pkey RENAME TO web_events_unpartitioned_pkey;

CREATE TABLE shop.web_events (LIKE shop.web_events_unpartitioned INCLUDING DEFAULTS)
    PARTITION BY RANGE (event_time);

-- One partition per month, and a default partition so an unexpected date never fails an insert.
DO $$
DECLARE
    m DATE;
BEGIN
    FOR m IN SELECT GENERATE_SERIES(DATE '2025-01-01', DATE '2026-12-01', INTERVAL '1 month')::DATE
    LOOP
        EXECUTE FORMAT(
            'CREATE TABLE shop.web_events_%s PARTITION OF shop.web_events FOR VALUES FROM (%L) TO (%L)',
            TO_CHAR(m, 'YYYY_MM'), m, m + INTERVAL '1 month');
    END LOOP;
END $$;
CREATE TABLE shop.web_events_default PARTITION OF shop.web_events DEFAULT;

INSERT INTO shop.web_events SELECT * FROM shop.web_events_unpartitioned;

-- The primary key of a partitioned table must include the partition key.
ALTER TABLE shop.web_events ADD PRIMARY KEY (event_id, event_time);
-- BRIN keeps one small summary per block range. Events arrive in time order, so it can skip
-- most blocks of a partition for a narrow date range, at a tiny fraction of a B-tree's size.
CREATE INDEX ix_web_events_time_brin ON shop.web_events USING BRIN (event_time);
ANALYZE shop.web_events;
```

### Plan after

```text
GroupAggregate  (cost=9451.77..12817.64 rows=79197 width=44) (actual time=20.008..33.752 rows=14 loops=1)
  Group Key: ((web_events.event_time)::date)
  Buffers: shared hit=733
  ->  Sort  (cost=9451.77..9649.76 rows=79197 width=14) (actual time=19.010..22.171 rows=80115 loops=1)
        Sort Key: ((web_events.event_time)::date)
        Sort Method: quicksort  Memory: 6326kB
        Buffers: shared hit=733
        ->  Bitmap Heap Scan on web_events_2026_11 web_events  (cost=23.29..3007.84 rows=79197 width=14) (actual time=0.191..9.321 rows=80115 loops=1)
              Recheck Cond: ((event_time >= '2026-11-17 00:00:00'::timestamp without time zone) AND (event_time < '2026-12-01 00:00:00'::timestamp without time zone))
              Rows Removed by Index Recheck: 3559
              Heap Blocks: lossy=731
              Buffers: shared hit=733
              ->  Bitmap Index Scan on web_events_2026_11_event_time_idx  (cost=0.00..3.49 rows=85837 width=0) (actual time=0.018..0.019 rows=7310 loops=1)
                    Index Cond: ((event_time >= '2026-11-17 00:00:00'::timestamp without time zone) AND (event_time < '2026-12-01 00:00:00'::timestamp without time zone))
                    Buffers: shared hit=2
Planning:
  Buffers: shared hit=1
Planning Time: 0.111 ms
Execution Time: 34.275 ms
```

## Timing

| | Runs | Median | p95 |
|---|---:|---:|---:|
| Before | 15 | 91.7 ms | 98.0 ms |
| After | 15 | 31.8 ms | 34.1 ms |

## Trade-off

A one-off migration that copies the table. The primary key must include the partition key, so it becomes (event_id, event_time), a wider index that accounts for most of the extra storage below. Each month needs its partition created in advance (a default partition catches anything unexpected). In return, deleting old history becomes `DROP TABLE` on a partition instead of a slow DELETE, and the BRIN index is a tiny fraction of the size a B-tree on event_time would be.

| Cost of the fix | Measured |
|---|---|
| Build time (`setup.sql`) | 5.76 s |
| Extra storage | 33.4 MB (shop.web_events_unpartitioned replaced) |
| Insert 50,000 new events | 105 ms before, 117 ms after (+11%) |

_Measured by `make bench` on the machine described in [results/machine.md](../../results/machine.md)._
