-- 明細行（受注番号×行番号）が重複していないこと
SELECT order_id, line_no, COUNT(*) AS n FROM fct_order_lines GROUP BY ALL HAVING COUNT(*) > 1;
