/*
04_rfm.sql

Question: how can customers be grouped by how recently, how often and how
much they bought (RFM)?

Tables: orders, customers, order_items.
Unit: customer_unique_id (one real person; customer_id changes per order).
Exclusions: orders with status canceled or unavailable.

Method:
  - recency_days: days between the customer's last order and the latest
    order date in the data (smaller = more recent).
  - frequency: number of orders per customer.
  - monetary: total item value per customer.
  - r_score and m_score use NTILE(5), scoring from 1 (worst) to 5 (best).
    Recency is ordered DESC so the most recent customers get 5.
  - f_score uses fixed thresholds (1 order = 1, 2 = 2, 3 or more = 3),
    because about 97% of customers ordered only once and NTILE on
    frequency would split identical values across different scores.

Segments (checked in this order, the first match wins):
  champion  r >= 4 and f >= 2 and m >= 4
  recent    r >= 4
  at risk   r <= 2 and m >= 4
  lapsed    r <= 2
  other     everything else

Sanity check: the segment counts add up to the total number of customers
(94,983).
*/

WITH frequency AS (
  SELECT customer_unique_id, COUNT(*) AS frequency
  FROM orders o
  INNER JOIN customers c ON o.customer_id = c.customer_id
  WHERE o.order_status NOT IN ('canceled', 'unavailable')
  GROUP BY c.customer_unique_id
),
recency AS (
  SELECT c.customer_unique_id,
    ROUND(julianday((SELECT MAX(order_purchase_timestamp) FROM orders)) - julianday(MAX(o.order_purchase_timestamp)), 0) AS recency_days
  FROM orders o
  INNER JOIN customers c ON o.customer_id = c.customer_id
  WHERE o.order_status NOT IN ('canceled', 'unavailable')
  GROUP BY c.customer_unique_id
),
money AS (
  SELECT c.customer_unique_id,
    SUM(oi.total_item_value) AS monetary
  FROM order_items oi
  INNER JOIN orders o ON oi.order_id = o.order_id
  INNER JOIN customers c ON o.customer_id = c.customer_id
  WHERE o.order_status NOT IN ('canceled', 'unavailable')
  GROUP BY c.customer_unique_id
),
combined AS (
  SELECT f.customer_unique_id, r.recency_days, f.frequency, m.monetary
  FROM frequency f
  INNER JOIN recency r ON f.customer_unique_id = r.customer_unique_id
  INNER JOIN money m ON f.customer_unique_id = m.customer_unique_id
),
scored AS (
  SELECT customer_unique_id, recency_days, frequency, monetary,
    NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
    CASE
      WHEN frequency = 1 THEN 1
      WHEN frequency = 2 THEN 2
      ELSE 3
    END AS f_score,
    NTILE(5) OVER (ORDER BY monetary ASC) AS m_score
  FROM combined
),
segmented AS (
  SELECT customer_unique_id, r_score, f_score, m_score,
    CASE
      WHEN r_score >= 4 AND f_score >= 2 AND m_score >= 4 THEN 'champion'
      WHEN r_score >= 4 THEN 'recent'
      WHEN r_score <= 2 AND m_score >= 4 THEN 'at risk'
      WHEN r_score <= 2 THEN 'lapsed'
      ELSE 'other'
    END AS segment
  FROM scored
)
SELECT segment, COUNT(*) AS customers
FROM segmented
GROUP BY segment
ORDER BY customers DESC;
