-- ${events} storefront events, appended in time order like a real event log (about 5 per session).
INSERT INTO shop.web_events (event_id, event_time, session_id, customer_key, event_type, page)
SELECT g,
       TIMESTAMP '2025-01-01' + ((g - 1 + 0.99 * r_jitter) / ${events}) * INTERVAL '699 days',
       (g - 1) / 5,
       CASE WHEN r_login < 0.4 THEN 1 + FLOOR(r_customer * ${customers})::INT END,
       event_type,
       CASE event_type WHEN 'page_view' THEN '/' WHEN 'product_view' THEN '/products'
            WHEN 'add_to_cart' THEN '/cart' WHEN 'checkout' THEN '/checkout' ELSE '/thank-you' END
FROM (
    SELECT g, r_jitter, r_login, r_customer,
           CASE WHEN r_type < 0.70 THEN 'page_view' WHEN r_type < 0.90 THEN 'product_view'
                WHEN r_type < 0.96 THEN 'add_to_cart' WHEN r_type < 0.99 THEN 'checkout'
                ELSE 'purchase' END AS event_type
    FROM (SELECT g::BIGINT AS g, random() AS r_jitter, random() AS r_login, random() AS r_customer,
                 random() AS r_type
          FROM GENERATE_SERIES(1, ${events}) AS g) AS draws
) AS e;
