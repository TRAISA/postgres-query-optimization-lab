-- Put the original, unpartitioned table back (no-op if the fix is not applied).
DO $$
BEGIN
    IF TO_REGCLASS('shop.web_events_unpartitioned') IS NOT NULL THEN
        DROP TABLE shop.web_events;
        ALTER TABLE shop.web_events_unpartitioned RENAME TO web_events;
        ALTER INDEX shop.web_events_unpartitioned_pkey RENAME TO web_events_pkey;
    END IF;
END $$;
