-- Supporting index: the last 30 days of orders become one small index range instead of a
-- full scan. In production, add CONCURRENTLY.
CREATE INDEX ix_fact_orders_order_date ON shop.fact_orders (order_date);
