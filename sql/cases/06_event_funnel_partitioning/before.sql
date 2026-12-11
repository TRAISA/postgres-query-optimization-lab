-- Dashboard: daily storefront funnel for the last 14 days.
-- web_events is one 4-million-row table, so every load scans 23 months of events to use 2 weeks.
SELECT event_time::DATE AS day,
       COUNT(*) FILTER (WHERE event_type = 'page_view') AS page_views,
       COUNT(*) FILTER (WHERE event_type = 'product_view') AS product_views,
       COUNT(*) FILTER (WHERE event_type = 'add_to_cart') AS add_to_carts,
       COUNT(*) FILTER (WHERE event_type = 'checkout') AS checkouts,
       COUNT(*) FILTER (WHERE event_type = 'purchase') AS purchases
FROM shop.web_events
WHERE event_time >= TIMESTAMP '2026-11-17'
  AND event_time < TIMESTAMP '2026-12-01'
GROUP BY event_time::DATE
ORDER BY day;
