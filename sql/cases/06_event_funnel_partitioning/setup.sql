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
