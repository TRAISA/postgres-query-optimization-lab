-- Composite B-tree index in the query's filter and sort order. INCLUDE stores the displayed
-- columns in the index too, so PostgreSQL answers from the index alone (an index-only scan).
-- In production, add CONCURRENTLY so the build does not block new orders.
CREATE INDEX ix_fact_orders_customer_history
    ON shop.fact_orders (customer_key, order_date DESC, order_id DESC)
    INCLUDE (status, total_amount);
