-- Dashboard: top 5 products by revenue in each category, last 30 days.
-- A correlated LIMIT subquery: the order data is read and joined once per category.
SELECT cat.category_name, top.product_key, top.product_name, top.revenue
FROM shop.dim_product_category AS cat
CROSS JOIN LATERAL (
    SELECT p.product_key, p.product_name, SUM(i.line_amount) AS revenue
    FROM shop.fact_order_items AS i
    JOIN shop.fact_orders AS o ON o.order_id = i.order_id
    JOIN shop.dim_product AS p ON p.product_key = i.product_key
    WHERE p.category_key = cat.category_key
      AND o.status <> 'cancelled'
      AND o.order_date BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'
    GROUP BY p.product_key, p.product_name
    ORDER BY revenue DESC, p.product_key
    LIMIT 5
) AS top
ORDER BY cat.category_name, top.revenue DESC, top.product_key;
