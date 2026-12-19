-- raw層の受注番号の種類数と、ファクトに入った受注数が一致すること（取りこぼしがないこと）
SELECT raw_orders, fct_orders
FROM (
    SELECT
        (SELECT COUNT(DISTINCT order_id) FROM read_parquet('datalake/raw/orders/**/*.parquet', hive_partitioning = true)) AS raw_orders,
        (SELECT COUNT(DISTINCT order_id) FROM fct_order_lines) AS fct_orders
)
WHERE raw_orders <> fct_orders;
