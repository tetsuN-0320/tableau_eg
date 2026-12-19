-- =====================================================================
-- stg_order_items: 受注明細（raw → staging）
--   1. 受注ヘッダと同じく、最後に取り込んだ行を採用
--   2. SKUコードの大文字小文字・前後の空白をそろえる
-- =====================================================================
CREATE OR REPLACE VIEW stg_order_items AS
SELECT
    order_id,
    CAST(line_no AS INTEGER)    AS line_no,
    UPPER(TRIM(sku))            AS sku,
    CAST(quantity AS INTEGER)   AS quantity,
    CAST(list_price AS INTEGER) AS list_price,
    CAST(unit_price AS INTEGER) AS unit_price
FROM read_parquet('datalake/raw/order_items/**/*.parquet', hive_partitioning = true)
QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id, line_no ORDER BY _ingested_at DESC) = 1;
