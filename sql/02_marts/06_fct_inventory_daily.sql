-- =====================================================================
-- fct_inventory_daily: 在庫の日次推移（1行 = 日付×SKU）。SKUを選んで推移を見る用途
-- =====================================================================
CREATE OR REPLACE TABLE fct_inventory_daily AS
SELECT
    i.snapshot_date,
    i.sku,
    p.product_name,
    p.category,
    abc.abc_class,
    i.on_hand_qty,
    i.on_order_qty,
    i.on_hand_qty = 0              AS is_stockout,
    i.on_hand_qty * p.unit_cost    AS inventory_value
FROM stg_inventory AS i
JOIN stg_products          AS p   ON i.sku = p.sku
LEFT JOIN mart_product_abc AS abc ON i.sku = abc.sku;
