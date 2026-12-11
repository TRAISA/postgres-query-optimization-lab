-- Partial index: only rows WHERE status = 'shipped' (orders still in transit) are indexed.
-- Delivered orders leave the index, so it stays small however large the table grows.
-- In production, add CONCURRENTLY.
CREATE INDEX ix_fact_orders_in_transit_eta
    ON shop.fact_orders (estimated_delivery_date, order_id)
    WHERE status = 'shipped';
