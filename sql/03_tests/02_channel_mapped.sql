-- すべての店舗名がチャネルに名寄せされていること（新しい表記ゆれが来たら seeds/channel_mapping.csv に追加する）
SELECT o.order_id, r.shop_name
FROM stg_orders AS o
JOIN read_parquet('datalake/raw/orders/**/*.parquet', hive_partitioning = true) AS r ON o.order_id = r.order_id
WHERE o.channel_code IS NULL;
