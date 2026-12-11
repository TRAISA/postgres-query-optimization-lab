-- Orders and order lines. Every customer orders on signup day. ${repeat_orders} repeat orders go
-- mostly to a loyal minority (low customer keys) and mostly soon after signup, so retention
-- decays month by month.
CREATE TEMP TABLE tmp_first_orders AS
SELECT customer_key, signup_date AS order_date, random() AS tiebreak
FROM shop.dim_customer
ORDER BY customer_key;

CREATE TEMP TABLE tmp_repeat_draws AS
SELECT g, 1 + FLOOR(POWER(random(), 1.3) * ${customers})::INT AS customer_key,
       random() AS u, random() AS tiebreak
FROM GENERATE_SERIES(1, ${repeat_orders}) AS g;

CREATE TEMP TABLE tmp_orders AS
WITH all_orders AS (
    SELECT customer_key, order_date, tiebreak FROM tmp_first_orders
    UNION ALL
    SELECT r.customer_key,
           c.signup_date + 1 + FLOOR(POWER(r.u, 2.2) * (DATE '2026-11-30' - c.signup_date))::INT,
           r.tiebreak
    FROM tmp_repeat_draws AS r
    JOIN shop.dim_customer AS c USING (customer_key)
)
SELECT ROW_NUMBER() OVER (ORDER BY order_date, customer_key, tiebreak) AS order_id,
       customer_key, order_date
FROM all_orders
WHERE order_date <= DATE '2026-11-30';

-- Random parts of each order header, drawn in order_id order.
CREATE TEMP TABLE tmp_order_draws AS
SELECT order_id, random() AS r_hour, random() AS r_minute, random() AS r_cancel,
       random() AS r_transit, 1 + FLOOR(random() * 4.2)::INT AS n_lines
FROM tmp_orders
ORDER BY order_id;

-- 1 to 5 lines per order; popular products (low keys) sell more often; 10% of lines discounted.
CREATE TEMP TABLE tmp_lines AS
SELECT o.order_id, l.line_no,
       1 + FLOOR(POWER(random(), 1.4) * 1200)::INT AS product_key,
       CASE WHEN random() < 0.15 THEN 2 ELSE 1 END AS quantity,
       CASE WHEN random() < 0.10 THEN 0.9 ELSE 1.0 END AS discount
FROM (SELECT order_id, n_lines FROM tmp_order_draws ORDER BY order_id) AS o
CROSS JOIN LATERAL GENERATE_SERIES(1, o.n_lines) AS l(line_no);

INSERT INTO shop.fact_order_items (order_id, line_no, product_key, quantity, unit_price, line_amount)
SELECT l.order_id, l.line_no, l.product_key, l.quantity,
       ROUND(p.list_price * l.discount, 2),
       ROUND(p.list_price * l.discount, 2) * l.quantity
FROM tmp_lines AS l
JOIN shop.dim_product AS p USING (product_key)
ORDER BY l.order_id, l.line_no;

-- Delivery: remote provinces get a longer estimate. Orders from the last 10 days are still in
-- transit ("shipped"); the oldest of those are already past their estimated delivery date.
INSERT INTO shop.fact_orders (order_id, customer_key, order_date, order_ts, status,
                              estimated_delivery_date, delivered_date, is_late, total_amount)
SELECT o.order_id, o.customer_key, o.order_date,
       o.order_date + MAKE_INTERVAL(hours => FLOOR(d.r_hour * 24)::INT,
                                    mins => FLOOR(d.r_minute * 60)::INT),
       s.status,
       s.estimated,
       CASE WHEN s.status = 'delivered' THEN o.order_date + s.transit_days END,
       CASE WHEN s.status = 'delivered' THEN o.order_date + s.transit_days > s.estimated END,
       t.total
FROM tmp_orders AS o
JOIN tmp_order_draws AS d USING (order_id)
JOIN shop.dim_customer AS c USING (customer_key)
JOIN (SELECT order_id, SUM(line_amount) AS total
      FROM shop.fact_order_items GROUP BY order_id) AS t USING (order_id)
CROSS JOIN LATERAL (
    SELECT CASE WHEN d.r_cancel < 0.03 THEN 'cancelled'
                WHEN o.order_date > DATE '2026-11-20' THEN 'shipped'
                ELSE 'delivered' END AS status,
           o.order_date + CASE WHEN c.province IN ('NL', 'PE', 'YT') THEN 10 ELSE 5 END AS estimated,
           2 + FLOOR(d.r_transit * 8)::INT AS transit_days
) AS s
ORDER BY o.order_id;
