/*
02_delivery_performance.sql

Question: how does actual delivery compare with the estimated delivery
date, by customer state?

Tables: orders, customers (joined on customer_id).
Method: gap in days = estimated delivery date - actual delivery date,
averaged per state.
Reading the result: a POSITIVE gap means orders arrive EARLIER than
estimated; a negative gap means later.
Notes:
  - Orders with no delivery date are excluded (WHERE ... IS NOT NULL),
    because they have not been delivered and cannot have a gap.
  - COUNT(*) is the number of delivered orders behind each average.
*/

SELECT c.customer_state,
  COUNT(*) AS delivered_orders,
  ROUND(AVG(julianday(order_estimated_delivery_date) - julianday(order_delivered_customer_date)), 1) AS avg_gap_days
FROM orders o
INNER JOIN customers c ON o.customer_id = c.customer_id
WHERE o.order_delivered_customer_date IS NOT NULL
GROUP BY c.customer_state
ORDER BY avg_gap_days DESC;
