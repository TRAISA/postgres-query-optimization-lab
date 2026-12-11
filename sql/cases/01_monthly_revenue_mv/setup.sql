-- Pre-compute the chart's numbers once, in a materialized view.
CREATE MATERIALIZED VIEW shop.mv_monthly_category_revenue AS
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
GROUP BY d.month_start, c.category_name;

-- A unique index lets REFRESH MATERIALIZED VIEW CONCURRENTLY swap in new numbers
-- without blocking dashboards that are reading the view.
CREATE UNIQUE INDEX ux_mv_monthly_category_revenue
    ON shop.mv_monthly_category_revenue (month_start, category_name);
ANALYZE shop.mv_monthly_category_revenue;
