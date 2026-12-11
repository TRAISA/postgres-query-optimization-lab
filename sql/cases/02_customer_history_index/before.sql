-- Dashboard: order history drill-down for one customer (newest 50 orders).
-- No index on customer_key, so every click scans all ~600,000 orders.
SELECT order_id, order_date, status, total_amount
FROM shop.fact_orders
WHERE customer_key = 1
ORDER BY order_date DESC, order_id DESC
LIMIT 50;
