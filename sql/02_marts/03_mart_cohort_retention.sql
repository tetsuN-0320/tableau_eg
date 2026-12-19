-- =====================================================================
-- mart_cohort_retention: 初回購入月（コホート）別の継続率（1行 = チャネル×コホート月×経過月）
--   retention_rate = その月に購入した顧客数 ÷ コホートの顧客数
--   Tableauで全チャネル合計を出すときは SUM(active_customers) / SUM(cohort_size) で計算する
-- =====================================================================
CREATE OR REPLACE TABLE mart_cohort_retention AS
WITH cust_month AS (
    SELECT DISTINCT customer_id, channel_name, channel_sort, cohort_month, order_month
    FROM fct_order_lines
    WHERE is_valid_sale
),
sizes AS (
    SELECT channel_name, cohort_month, COUNT(DISTINCT customer_id) AS cohort_size
    FROM cust_month
    GROUP BY ALL
),
active AS (
    SELECT
        channel_name,
        channel_sort,
        cohort_month,
        DATE_DIFF('month', cohort_month, order_month) AS months_since_first,
        COUNT(DISTINCT customer_id)                   AS active_customers
    FROM cust_month
    GROUP BY ALL
)
SELECT
    a.channel_name,
    a.channel_sort,
    a.cohort_month,
    a.months_since_first,
    a.active_customers,
    s.cohort_size,
    CAST(a.active_customers AS DOUBLE) / s.cohort_size AS retention_rate
FROM active AS a
JOIN sizes  AS s
    ON a.channel_name = s.channel_name AND a.cohort_month = s.cohort_month
ORDER BY a.channel_sort, a.cohort_month, a.months_since_first;
