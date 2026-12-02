/*
03_mom_revenue_growth.sql

Question: how does monthly revenue change from one month to the next?

Tables: orders, order_items (joined on order_id).
Method:
  1. monthly: total item value per purchase month (strftime('%Y-%m')).
  2. with_prev: LAG() brings the previous month's revenue onto each row.
  3. Growth % = (revenue - prev_revenue) * 100.0 / prev_revenue.
Notes:
  - Orders with status canceled or unavailable are excluded.
  - Only order_items is summed. order_payments is NOT joined: an order
    can have several payments, which would duplicate rows and inflate
    revenue.
  - Months are limited to 2017-01 through 2018-08.
  - Sanity check: the sum of monthly revenue before the date filter
    equals the total item value for the same statuses (15,735,527.03).
*/

WITH monthly AS (
  SELECT strftime('%Y-%m', o.order_purchase_timestamp) AS month,
    SUM(oi.total_item_value) AS revenue
  FROM orders o
  INNER JOIN order_items oi ON o.order_id = oi.order_id
  WHERE o.order_status IN ('approved', 'created', 'delivered', 'invoiced', 'processing', 'shipped')
  GROUP BY strftime('%Y-%m', o.order_purchase_timestamp)
),
with_prev AS (
  SELECT month, revenue,
    LAG(revenue) OVER (ORDER BY month) AS prev_revenue
  FROM monthly
)
SELECT month, revenue, prev_revenue,
  ROUND((revenue - prev_revenue) * 100.0 / prev_revenue, 1) AS mom_growth_pct
FROM with_prev
WHERE month BETWEEN '2017-01' AND '2018-08'
ORDER BY month;
