"""
02_build_warehouse.py
------------------------------------------------------------
データレイク（datalake/raw の Parquet）を DuckDB の SQL で変換し、
Tableau 用のデータ（tableau_data/*.csv）を書き出します。

  datalake/raw ──(sql/01_staging)──> staging ビュー（クレンジング・重複除去・名寄せ）
                ──(sql/02_marts)────> marts テーブル（分析用に集計・結合）
                ──(sql/03_tests)────> データ品質テスト（1件でも行が返れば失敗）
                ──(export)──────────> tableau_data/*.csv

本番では「S3 / GCS 上のデータレイク + Athena / BigQuery / Snowflake」で行う処理を、
ローカルの DuckDB で同じ SQL の書き方のまま再現しています。

使い方:
    python scripts/02_build_warehouse.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"
WAREHOUSE = ROOT / "warehouse" / "ec_warehouse.duckdb"
EXPORT_DIR = ROOT / "tableau_data"

# Tableau に渡すテーブル
EXPORTS = [
    "fct_order_lines",
    "mart_customer_rfm",
    "mart_cohort_retention",
    "mart_product_abc",
    "mart_inventory_status",
    "fct_inventory_daily",
]


def run_sql_files(con: duckdb.DuckDBPyConnection, folder: str) -> None:
    for f in sorted((SQL_DIR / folder).glob("*.sql")):
        t0 = time.time()
        con.execute(f.read_text(encoding="utf-8"))
        print(f"  ✓ {folder}/{f.name}  ({time.time() - t0:.1f}s)")


def run_tests(con: duckdb.DuckDBPyConnection) -> int:
    failures = 0
    for f in sorted((SQL_DIR / "03_tests").glob("*.sql")):
        rows = con.execute(f.read_text(encoding="utf-8")).fetchall()
        if rows:
            failures += 1
            print(f"  ✗ {f.name}: {len(rows)} 件の違反  例: {rows[:3]}")
        else:
            print(f"  ✓ {f.name}")
    return failures


def main() -> None:
    os.chdir(ROOT)  # SQL 内のパス（datalake/raw/...）はプロジェクト直下からの相対パス
    if not (ROOT / "datalake" / "raw").exists():
        sys.exit("datalake/raw がありません。先に scripts/01_generate_raw.py を実行してください。")

    WAREHOUSE.parent.mkdir(exist_ok=True)
    EXPORT_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(WAREHOUSE))

    print("[1/4] seeds（参照テーブル）を読み込み")
    for f in sorted((ROOT / "seeds").glob("*.csv")):
        con.execute(f"CREATE OR REPLACE TABLE seed_{f.stem} AS "
                    f"SELECT * FROM read_csv('seeds/{f.name}', header = true, auto_detect = true)")
        print(f"  ✓ seed_{f.stem}")

    print("[2/4] staging（raw をきれいにする）")
    run_sql_files(con, "01_staging")

    print("[3/4] marts（分析用テーブルを作る）")
    run_sql_files(con, "02_marts")

    print("[テスト] データ品質チェック")
    failures = run_tests(con)
    if failures:
        con.close()
        sys.exit(f"{failures} 件のテストが失敗しました。Tableau 用データは書き出していません。")

    print("[4/4] Tableau 用 CSV を書き出し")
    for t in EXPORTS:
        out = EXPORT_DIR / f"{t}.csv"
        con.execute(f"COPY (SELECT * FROM {t}) TO '{out.relative_to(ROOT).as_posix()}' (HEADER, DELIMITER ',')")
        n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  ✓ {out.relative_to(ROOT)}  {n:,} 行")

    # 確認用のサマリー
    print("\n=== サマリー ===")
    summary = con.execute("""
        SELECT YEAR(order_date) AS year,
               ROUND(SUM(net_sales) / 1e6, 1)               AS net_sales_million_yen,
               COUNT(DISTINCT order_id) FILTER (WHERE is_valid_sale) AS orders,
               ROUND(SUM(gross_profit) / SUM(net_sales), 3)  AS gross_margin
        FROM fct_order_lines GROUP BY 1 ORDER BY 1
    """).fetchall()
    for y, s, o, m in summary:
        print(f"  {y}年: 売上 {s:,.1f} 百万円 / 受注 {o:,} 件 / 粗利率 {m:.1%}")
    con.close()
    print(f"\n完了: {EXPORT_DIR}")


if __name__ == "__main__":
    main()
