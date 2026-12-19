-- 明細のSKUがすべて商品マスタに存在すること
SELECT DISTINCT sku FROM fct_order_lines WHERE product_name IS NULL;
