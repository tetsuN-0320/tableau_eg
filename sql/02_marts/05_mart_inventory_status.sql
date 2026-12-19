-- =====================================================================
-- mart_inventory_status: 最新日の在庫状況（1行 = SKU）
--   在庫日数 = 現在庫 ÷ 直近28日の1日あたり出荷数
--   判定: 欠品（在庫0）/ 欠品リスク（14日未満）/ 過剰在庫（120日超、または直近28日の出荷なし）/ 適正
-- =====================================================================
CREATE OR REPLACE TABLE mart_inventory_status AS
WITH latest AS (
    SELECT MAX(snapshot_date) AS d FROM stg_inventory
),
demand AS (
    SELECT f.sku, SUM(f.quantity) / 28.0 AS avg_daily_units_28d
    FROM fct_order_lines AS f
    CROSS JOIN latest AS l
    WHERE f.is_valid_sale
      AND f.order_date >  l.d - INTERVAL 28 DAY
      AND f.order_date <= l.d
    GROUP BY f.sku
),
stockout AS (
    SELECT i.sku, COUNT(*) FILTER (WHERE i.on_hand_qty = 0) AS stockout_days_90d
    FROM stg_inventory AS i
    CROSS JOIN latest AS l
    WHERE i.snapshot_date > l.d - INTERVAL 90 DAY
    GROUP BY i.sku
),
base AS (
    SELECT
        i.snapshot_date,
        i.sku,
        p.product_name,
        p.category,
        abc.abc_class,
        i.on_hand_qty,
        i.on_order_qty,
        COALESCE(d.avg_daily_units_28d, 0)                       AS avg_daily_units_28d,
        i.on_hand_qty / NULLIF(d.avg_daily_units_28d, 0)         AS days_of_cover,
        i.on_hand_qty * p.unit_cost                              AS inventory_value,
        COALESCE(so.stockout_days_90d, 0)                        AS stockout_days_90d
    FROM stg_inventory AS i
    JOIN latest            AS l   ON i.snapshot_date = l.d
    JOIN stg_products      AS p   ON i.sku = p.sku
    LEFT JOIN demand       AS d   ON i.sku = d.sku
    LEFT JOIN stockout     AS so  ON i.sku = so.sku
    LEFT JOIN mart_product_abc AS abc ON i.sku = abc.sku
)
SELECT
    *,
    CASE
        WHEN on_hand_qty = 0                              THEN '欠品'
        WHEN days_of_cover IS NULL OR days_of_cover > 120 THEN '過剰在庫'
        WHEN days_of_cover < 14                           THEN '欠品リスク'
        ELSE '適正'
    END AS inventory_status,
    CASE
        WHEN on_hand_qty = 0                              THEN 1
        WHEN days_of_cover IS NULL OR days_of_cover > 120 THEN 3
        WHEN days_of_cover < 14                           THEN 2
        ELSE 4
    END AS inventory_status_order
FROM base;
