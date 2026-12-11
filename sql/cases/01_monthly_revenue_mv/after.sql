-- The page now reads about 140 pre-computed rows.
SELECT month_start, category_name, revenue, units
FROM shop.mv_monthly_category_revenue
ORDER BY month_start, category_name;
