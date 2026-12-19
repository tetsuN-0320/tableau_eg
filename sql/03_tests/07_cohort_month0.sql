-- コホートの経過0か月目の継続率が100%であること
SELECT * FROM mart_cohort_retention WHERE months_since_first = 0 AND active_customers <> cohort_size;
