-- =====================================================================
-- stg_orders: 受注ヘッダ（raw → staging）
--   1. 同じ受注が複数回取り込まれている場合、最後に取り込んだ行を採用（ステータス変更を反映）
--   2. 店舗名の表記ゆれをチャネルコードに名寄せ（seeds/channel_mapping.csv）
--   3. UTCで保存された受注日時を日本時間に変換
-- =====================================================================
CREATE OR REPLACE VIEW stg_orders AS
WITH src AS (
    SELECT *
    FROM read_parquet('datalake/raw/orders/**/*.parquet', hive_partitioning = true)
),
latest AS (
    SELECT *
    FROM src
    QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY _ingested_at DESC) = 1
)
SELECT
    l.order_id,
    m.channel_code,
    l.customer_id,
    -- 日本はサマータイムがないため、+9時間でJSTに変換
    CAST(l.order_ts_utc AS TIMESTAMP) + INTERVAL 9 HOUR                  AS order_ts_jst,
    CAST(CAST(l.order_ts_utc AS TIMESTAMP) + INTERVAL 9 HOUR AS DATE)    AS order_date,
    CAST(l.status_code AS INTEGER)                                       AS status_code,
    l.payment_method,
    CAST(l.shipping_fee AS INTEGER)                                      AS shipping_fee,
    CAST(l._ingested_at AS TIMESTAMP)                                    AS _ingested_at,
    l._source_file
FROM latest AS l
LEFT JOIN seed_channel_mapping AS m
    ON TRIM(l.shop_name) = m.raw_shop_name;
