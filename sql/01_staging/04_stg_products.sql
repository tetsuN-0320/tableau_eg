-- =====================================================================
-- stg_products: 商品マスタ（raw → staging）。最新スナップショットを採用
-- =====================================================================
CREATE OR REPLACE VIEW stg_products AS
SELECT
    UPPER(TRIM(sku))              AS sku,
    product_name,
    category,
    CAST(list_price AS INTEGER)   AS list_price,
    CAST(unit_cost AS INTEGER)    AS unit_cost,
    CAST(launch_date AS DATE)     AS launch_date,
    is_active
FROM read_parquet('datalake/raw/products/**/*.parquet', hive_partitioning = true)
QUALIFY ROW_NUMBER() OVER (PARTITION BY UPPER(TRIM(sku)) ORDER BY snapshot_date DESC) = 1;
