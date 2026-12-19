-- 受注番号が重複していないこと（重複取り込みが除去されていること）
SELECT order_id, COUNT(*) AS n FROM stg_orders GROUP BY order_id HAVING COUNT(*) > 1;
