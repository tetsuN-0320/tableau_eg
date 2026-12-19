-- =====================================================================
-- mart_customer_rfm: 顧客ごとのRFMスコアとセグメント（1行 = 顧客1人）
--   基準日 = データ内の最新受注日
--   R（最終購入からの日数）と F（購入回数）はルールで5段階、M（累計購入額）は5分位
-- =====================================================================
CREATE OR REPLACE TABLE mart_customer_rfm AS
WITH as_of AS (
    SELECT MAX(order_date) AS as_of_date FROM fct_order_lines
),
cust AS (
    SELECT
        customer_id,
        channel_name,
        customer_prefecture,
        customer_age_band,
        cohort_month,
        MIN(order_date)          AS first_order_date,
        MAX(order_date)          AS last_order_date,
        COUNT(DISTINCT order_id) AS frequency,
        SUM(net_sales)           AS monetary
    FROM fct_order_lines
    WHERE is_valid_sale
    GROUP BY ALL
),
scored AS (
    SELECT
        c.*,
        a.as_of_date,
        DATE_DIFF('day', c.last_order_date, a.as_of_date) AS recency_days,
        CASE
            WHEN DATE_DIFF('day', c.last_order_date, a.as_of_date) <= 30  THEN 5
            WHEN DATE_DIFF('day', c.last_order_date, a.as_of_date) <= 90  THEN 4
            WHEN DATE_DIFF('day', c.last_order_date, a.as_of_date) <= 180 THEN 3
            WHEN DATE_DIFF('day', c.last_order_date, a.as_of_date) <= 365 THEN 2
            ELSE 1
        END AS r_score,
        CASE
            WHEN c.frequency >= 6 THEN 5
            WHEN c.frequency >= 4 THEN 4
            WHEN c.frequency = 3  THEN 3
            WHEN c.frequency = 2  THEN 2
            ELSE 1
        END AS f_score,
        NTILE(5) OVER (ORDER BY c.monetary) AS m_score
    FROM cust AS c
    CROSS JOIN as_of AS a
)
SELECT
    *,
    CASE
        WHEN r_score >= 4 AND f_score >= 4 THEN 'ロイヤル顧客'
        WHEN r_score >= 3 AND f_score >= 2 THEN 'リピーター'
        WHEN r_score >= 4 AND f_score = 1  THEN '新規顧客'
        WHEN r_score <= 2 AND f_score >= 3 THEN '離反リスク'
        WHEN r_score <= 2                  THEN '休眠顧客'
        ELSE '様子見'
    END AS segment,
    CASE
        WHEN r_score >= 4 AND f_score >= 4 THEN 1
        WHEN r_score >= 3 AND f_score >= 2 THEN 2
        WHEN r_score >= 4 AND f_score = 1  THEN 3
        WHEN r_score <= 2 AND f_score >= 3 THEN 5
        WHEN r_score <= 2                  THEN 6
        ELSE 4
    END AS segment_order
FROM scored;
