-- =====================================================================
-- stg_customers: 顧客マスタ（raw → staging）
--   1. 複数時点のスナップショットから、顧客ごとに最新のものを採用
--   2. 都道府県の表記ゆれ（「東京」「青森」など）を正式名称にそろえ、欠損は「不明」にする
-- =====================================================================
CREATE OR REPLACE VIEW stg_customers AS
WITH latest AS (
    SELECT *
    FROM read_parquet('datalake/raw/customers/**/*.parquet', hive_partitioning = true)
    QUALIFY ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY snapshot_date DESC) = 1
)
SELECT
    customer_id,
    CASE
        WHEN prefecture IS NULL OR TRIM(prefecture) = '' THEN '不明'
        WHEN prefecture = '東京'   THEN '東京都'
        WHEN prefecture = '大阪'   THEN '大阪府'
        WHEN prefecture = '京都'   THEN '京都府'
        WHEN prefecture = '北海道' THEN '北海道'
        WHEN prefecture LIKE '%県' OR prefecture LIKE '%都' OR prefecture LIKE '%府' THEN prefecture
        ELSE prefecture || '県'
    END                                                                       AS prefecture,
    age_band,
    CAST(CAST(registered_at_utc AS TIMESTAMP) + INTERVAL 9 HOUR AS DATE)      AS registered_date
FROM latest;
