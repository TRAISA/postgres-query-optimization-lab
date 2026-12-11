-- Write test: insert 50,000 new events (rolled back afterwards).
INSERT INTO shop.web_events (event_id, event_time, session_id, customer_key, event_type, page)
SELECT 1000000000 + g, TIMESTAMP '2026-11-01' + g * INTERVAL '30 seconds', 900000000 + g / 5,
       NULL, 'page_view', '/'
FROM GENERATE_SERIES(1, 50000) AS g;
