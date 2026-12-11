-- The cost of the fix: the view must be refreshed to pick up new orders (see docs/refresh_strategy.md).
REFRESH MATERIALIZED VIEW CONCURRENTLY shop.mv_monthly_category_revenue;
