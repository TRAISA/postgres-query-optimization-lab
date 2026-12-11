-- Dashboard: monthly revenue by product category (the trend chart on the overview page).
-- Every page load joins and aggregates all 1.5 million order lines again.
SELECT d.month_start,
       c.category_name,
       SUM(i.line_amount) AS revenue,
       SUM(i.quantity) AS units
FROM shop.fact_order_items AS i
JOIN shop.fact_orders AS o ON o.order_id = i.order_id
JOIN shop.dim_date AS d ON d.full_date = o.order_date
JOIN shop.dim_product AS p ON p.product_key = i.product_key
JOIN shop.dim_product_category AS c ON c.category_key = p.category_key
WHERE o.status <> 'cancelled'
GROUP BY d.month_start, c.category_name
ORDER BY d.month_start, c.category_name;
