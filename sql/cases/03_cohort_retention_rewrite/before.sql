-- Dashboard: cohort retention matrix for the last 12 signup cohorts, months 0 to 6.
-- Written the obvious way: two correlated subqueries per cell, so the orders table is
-- read again for every one of the ~60 cells.
SELECT c.cohort_month,
       m.month_number,
       (SELECT COUNT(*)
          FROM shop.dim_customer AS x
         WHERE x.cohort_month = c.cohort_month) AS cohort_size,
       (SELECT COUNT(DISTINCT o.customer_key)
          FROM shop.fact_orders AS o
          JOIN shop.dim_customer AS x ON x.customer_key = o.customer_key
         WHERE x.cohort_month = c.cohort_month
           AND o.status <> 'cancelled'
           AND o.order_date >= c.cohort_month + MAKE_INTERVAL(months => m.month_number)
           AND o.order_date < c.cohort_month + MAKE_INTERVAL(months => m.month_number + 1)
       ) AS active_customers
FROM (SELECT DISTINCT cohort_month
        FROM shop.dim_customer
       WHERE cohort_month >= DATE '2025-12-01') AS c
CROSS JOIN GENERATE_SERIES(0, 6) AS m(month_number)
WHERE c.cohort_month + MAKE_INTERVAL(months => m.month_number) <= DATE '2026-11-01'
ORDER BY c.cohort_month, m.month_number;
