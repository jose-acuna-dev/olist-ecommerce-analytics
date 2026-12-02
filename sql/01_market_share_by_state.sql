/*
01_market_share_by_state.sql

Question: what share of all orders comes from each state?

Tables: orders, customers (joined on customer_id).
Method: count orders per customer_state, divide by the total number of
orders, and express it as a percentage.
Notes:
  - INNER JOIN is used because every order should have a customer; an
    order with no matching customer would be dropped (checked in the
    pipeline's referential-integrity step).
  - 100.0 (not 100) forces decimal division in SQLite.
  - Sanity check: the percentages should add up to about 100.
*/

SELECT c.customer_state,
  COUNT(*) AS orders,
  ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM orders), 1) AS pct_of_orders
FROM orders o
INNER JOIN customers c ON o.customer_id = c.customer_id
GROUP BY c.customer_state
ORDER BY orders DESC;
