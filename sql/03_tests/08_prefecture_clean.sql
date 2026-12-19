-- 都道府県が47都道府県＋「不明」に収まっていること
SELECT COUNT(DISTINCT prefecture) AS n_prefectures FROM stg_customers HAVING COUNT(DISTINCT prefecture) > 48;
