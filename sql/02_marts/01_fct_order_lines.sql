-- =====================================================================
-- fct_order_lines: 受注明細ファクト（1行 = 受注明細1行）
--   Tableauのメインデータソース。売上・粗利・チャネル・顧客・商品の属性をまとめて持つ。
--   ・売上の定義: net_sales = 出荷完了の受注のみ（キャンセル・返品は0）
--   ・粗利: net_sales − 原価 − チャネル手数料（手数料率は seeds/channels.csv の仮の値）
--   ・初回購入・購入回数・コホート月は「出荷完了の受注」だけで判定
-- =====================================================================
CREATE OR REPLACE TABLE fct_order_lines AS
WITH orders AS (
    SELECT
        o.*,
        st.status_name, st.is_valid_sale, st.is_cancelled, st.is_returned,
        ch.channel_name, ch.fee_rate, ch.sort_order AS channel_sort
    FROM stg_orders AS o
    JOIN seed_order_status AS st ON o.status_code = st.status_code
    JOIN seed_channels     AS ch ON o.channel_code = ch.channel_code
),
customer_seq AS (
    SELECT
        order_id,
        ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_ts_jst, order_id)          AS customer_order_seq,
        CAST(DATE_TRUNC('month', MIN(order_date) OVER (PARTITION BY customer_id)) AS DATE)   AS cohort_month
    FROM orders
    WHERE is_valid_sale
),
joined AS (
    SELECT
        i.order_id,
        i.line_no,
        o.order_date,
        o.order_ts_jst,
        CAST(DATE_TRUNC('month', o.order_date) AS DATE)            AS order_month,
        o.channel_code,
        o.channel_name,
        o.channel_sort,
        o.customer_id,
        c.prefecture                                               AS customer_prefecture,
        c.age_band                                                 AS customer_age_band,
        cs.cohort_month,
        cs.customer_order_seq,
        COALESCE(cs.customer_order_seq = 1, FALSE)                 AS is_first_order,
        o.payment_method,
        o.status_name,
        o.is_valid_sale,
        o.is_cancelled,
        o.is_returned,
        i.sku,
        p.product_name,
        p.category,
        i.quantity,
        i.list_price,
        i.unit_price,
        p.unit_cost,
        o.fee_rate
    FROM stg_order_items      AS i
    JOIN orders               AS o  ON i.order_id = o.order_id
    LEFT JOIN customer_seq    AS cs ON i.order_id = cs.order_id
    LEFT JOIN stg_customers   AS c  ON o.customer_id = c.customer_id
    LEFT JOIN stg_products    AS p  ON i.sku = p.sku
)
SELECT
    * EXCLUDE (unit_cost, fee_rate),
    ROUND(1 - CAST(unit_price AS DOUBLE) / list_price, 2)                              AS discount_rate,
    unit_price * quantity                                                              AS gross_sales,
    CASE WHEN is_valid_sale THEN unit_price * quantity ELSE 0 END                      AS net_sales,
    CASE WHEN is_valid_sale THEN unit_cost * quantity ELSE 0 END                       AS cogs,
    CASE WHEN is_valid_sale THEN ROUND(unit_price * quantity * fee_rate) ELSE 0 END    AS channel_fee,
    CASE WHEN is_valid_sale
         THEN unit_price * quantity - unit_cost * quantity - ROUND(unit_price * quantity * fee_rate)
         ELSE 0 END                                                                    AS gross_profit
FROM joined;
