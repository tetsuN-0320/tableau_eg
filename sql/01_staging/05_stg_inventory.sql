-- =====================================================================
-- stg_inventory: 在庫の日次スナップショット（raw → staging）
-- =====================================================================
CREATE OR REPLACE VIEW stg_inventory AS
SELECT
    CAST(snapshot_date AS DATE)     AS snapshot_date,
    warehouse_code,
    UPPER(TRIM(sku))                AS sku,
    CAST(on_hand_qty AS INTEGER)    AS on_hand_qty,
    CAST(on_order_qty AS INTEGER)   AS on_order_qty
FROM read_parquet('datalake/raw/inventory_snapshots/**/*.parquet', hive_partitioning = true)
QUALIFY ROW_NUMBER() OVER (PARTITION BY snapshot_date, warehouse_code, sku ORDER BY _ingested_at DESC) = 1;
