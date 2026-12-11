-- Same matrix in one pass over the orders, using CTEs and a window function.
WITH customers AS (            -- cohort size comes from a window, not a subquery per cell
    SELECT customer_key,
           cohort_month,
           COUNT(*) OVER (PARTITION BY cohort_month) AS cohort_size
    FROM shop.dim_customer
    WHERE cohort_month >= DATE '2025-12-01'
),
activity AS (                  -- one row per customer and month in which they ordered
    SELECT DISTINCT
           c.cohort_month,
           c.customer_key,
           DATE_TRUNC('month', o.order_date)::DATE AS active_month
    FROM customers AS c
    JOIN shop.fact_orders AS o ON o.customer_key = c.customer_key
    WHERE o.status <> 'cancelled'
      AND o.order_date >= DATE '2025-12-01'
      AND o.order_date < c.cohort_month + INTERVAL '7 months'   -- months 0 to 6 only
),
grid AS (                      -- every cell, so cells with no active customers show 0
    SELECT k.cohort_month, k.cohort_size, m.month_number,
           (k.cohort_month + MAKE_INTERVAL(months => m.month_number))::DATE AS active_month
    FROM (SELECT DISTINCT cohort_month, cohort_size FROM customers) AS k
    CROSS JOIN GENERATE_SERIES(0, 6) AS m(month_number)
    WHERE k.cohort_month + MAKE_INTERVAL(months => m.month_number) <= DATE '2026-11-01'
)
SELECT g.cohort_month,
       g.month_number,
       g.cohort_size,
       COUNT(a.customer_key) AS active_customers
FROM grid AS g
LEFT JOIN activity AS a
       ON a.cohort_month = g.cohort_month
      AND a.active_month = g.active_month
GROUP BY g.cohort_month, g.month_number, g.cohort_size
ORDER BY g.cohort_month, g.month_number;
