-- Same query. The new index finds the customer's rows directly, already in display order.
SELECT order_id, order_date, status, total_amount
FROM shop.fact_orders
WHERE customer_key = 1
ORDER BY order_date DESC, order_id DESC
LIMIT 50;
