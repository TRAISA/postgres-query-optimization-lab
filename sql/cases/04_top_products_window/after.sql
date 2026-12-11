-- One pass: aggregate the last 30 days once, then rank inside each category with ROW_NUMBER().
WITH product_revenue AS (
    SELECT i.product_key, SUM(i.line_amount) AS revenue
    FROM shop.fact_orders AS o
    JOIN shop.fact_order_items AS i ON i.order_id = o.order_id
    WHERE o.status <> 'cancelled'
      AND o.order_date BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'
    GROUP BY i.product_key
),
ranked AS (
    SELECT c.category_name, p.product_key, p.product_name, r.revenue,
           ROW_NUMBER() OVER (PARTITION BY c.category_key
                              ORDER BY r.revenue DESC, p.product_key) AS rank_in_category
    FROM product_revenue AS r
    JOIN shop.dim_product AS p ON p.product_key = r.product_key
    JOIN shop.dim_product_category AS c ON c.category_key = p.category_key
)
SELECT category_name, product_key, product_name, revenue
FROM ranked
WHERE rank_in_category <= 5
ORDER BY category_name, revenue DESC, product_key;
