-- Write test: insert 20,000 new orders (rolled back afterwards).
INSERT INTO shop.fact_orders (order_id, customer_key, order_date, order_ts, status,
                              estimated_delivery_date, delivered_date, is_late, total_amount)
SELECT 1000000000 + g, 1 + (g * 7919) % 150000, DATE '2026-11-30',
       TIMESTAMP '2026-11-30' + g * INTERVAL '2 seconds', 'shipped', DATE '2026-12-05',
       NULL, NULL, 50 + g % 400
FROM GENERATE_SERIES(1, 20000) AS g;
