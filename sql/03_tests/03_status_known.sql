-- 受注ステータスがすべて定義済みであること
SELECT DISTINCT o.status_code
FROM stg_orders AS o
LEFT JOIN seed_order_status AS s ON o.status_code = s.status_code
WHERE s.status_code IS NULL;
