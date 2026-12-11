-- Same query. The partial index holds only the in-transit orders, in display order.
SELECT order_id,
       customer_key,
       order_date,
       estimated_delivery_date,
       DATE '2026-11-30' - estimated_delivery_date AS days_late,
       total_amount
FROM shop.fact_orders
WHERE status = 'shipped'
  AND estimated_delivery_date < DATE '2026-11-30'
ORDER BY estimated_delivery_date, order_id
LIMIT 200;
