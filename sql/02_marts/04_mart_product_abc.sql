-- =====================================================================
-- mart_product_abc: 商品のABC分析（直近12か月、1行 = SKU）
--   売上の大きい順に並べた累積構成比で A（〜70%）、B（〜90%）、C（残り）に分類
--   直近12か月に売上がない商品も C として残す
-- =====================================================================
CREATE OR REPLACE TABLE mart_product_abc AS
WITH as_of AS (
    SELECT MAX(order_date) AS as_of_date FROM fct_order_lines
),
sales_12m AS (
    SELECT
        f.sku,
        SUM(f.net_sales)                                        AS net_sales_12m,
        SUM(f.gross_profit)                                     AS gross_profit_12m,
        SUM(CASE WHEN f.is_valid_sale THEN f.quantity ELSE 0 END) AS units_12m
    FROM fct_order_lines AS f
    CROSS JOIN as_of AS a
    WHERE f.order_date > a.as_of_date - INTERVAL 1 YEAR
    GROUP BY f.sku
),
base AS (
    SELECT
        p.sku, p.product_name, p.category, p.list_price, p.unit_cost, p.launch_date,
        COALESCE(s.net_sales_12m, 0)    AS net_sales_12m,
        COALESCE(s.gross_profit_12m, 0) AS gross_profit_12m,
        COALESCE(s.units_12m, 0)        AS units_12m
    FROM stg_products AS p
    LEFT JOIN sales_12m AS s ON p.sku = s.sku
),
ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (ORDER BY net_sales_12m DESC, sku)                            AS sales_rank,
        net_sales_12m / NULLIF(SUM(net_sales_12m) OVER (), 0)                           AS sales_share,
        SUM(net_sales_12m) OVER (ORDER BY net_sales_12m DESC, sku
                                 ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
            / NULLIF(SUM(net_sales_12m) OVER (), 0)                                     AS cumulative_share
    FROM base
)
SELECT
    *,
    gross_profit_12m / NULLIF(net_sales_12m, 0) AS gross_margin_rate,
    CASE
        WHEN net_sales_12m = 0          THEN 'C'
        WHEN cumulative_share <= 0.70   THEN 'A'
        WHEN cumulative_share <= 0.90   THEN 'B'
        ELSE 'C'
    END AS abc_class
FROM ranked;
