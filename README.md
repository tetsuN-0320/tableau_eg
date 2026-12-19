# EC売上・顧客・在庫ダッシュボード（Tableau Public ポートフォリオ 作品1）

架空のインテリア・生活雑貨EC事業者「Sample Living Store」（楽天市場・Amazon・Yahoo!ショッピング・自社ECに出店）のデータを、
**本番でよくある「データレイク → SQLで変換 → BIツール」の流れ**で可視化するデモです。

> データはすべて乱数で作った架空のものです。実在の企業・顧客・取引とは関係ありません。
> チャネル手数料率・セール日程なども、それらしく設定した仮の値です。

## 全体の構成

```
 [1] 生データ（データレイク / raw層）           [2] SQLで変換（DuckDB）                  [3] 可視化
 datalake/raw/                                  sql/01_staging  … 汚れを落とす            tableau_data/*.csv
   orders/year=2025/month=06/*.parquet    ──▶     ・重複取り込みの除去                ──▶   ↓
   order_items/year=…/month=…/*.parquet           ・店舗名の表記ゆれを名寄せ                Tableau Public
   customers/snapshot_date=…/*.parquet            ・UTC → 日本時間                          （4画面のダッシュボード）
   products/snapshot_date=…/*.parquet             ・最新スナップショットの採用
   inventory_snapshots/year=…/month=…/            sql/02_marts    … 分析用テーブルを作る
                                                  sql/03_tests    … データ品質テスト
```

| このデモ                                        | 本番での例                                     |
| ------------------------------------------- | ----------------------------------------- |
| `datalake/raw`（ローカルのParquet、Hiveパーティション）    | Amazon S3 / Google Cloud Storage 上のデータレイク |
| DuckDB（`read_parquet` で直接クエリ）               | Athena / BigQuery の外部テーブル / Snowflake     |
| `sql/` の staging → marts の2層                | dbt などで管理する変換レイヤー（メダリオンの silver / gold）   |
| `sql/03_tests`（違反行が0件であることを確認）              | dbt test / データ品質チェック                      |
| `tableau_data/*.csv` を Tableau Public で読み込み | Tableau Desktop / Cloud からウェアハウスへ直接接続     |

Tableau Public はデータベースに直接接続できず、ファイル（CSV・Excel など）を読み込む形になります。
そのため、変換済みの分析用テーブルを最後に CSV として書き出しています。
本番環境なら、最後の書き出しを「ウェアハウスへの直接接続」に置き換えるだけで同じダッシュボードが動きます。

## 実行手順（Mac のターミナル）

```bash
git clone https://github.com/tetsuN-0320/tableau_eg.git
cd tableau_eg
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

python scripts/01_generate_raw.py        # 生データ（datalake/raw）を作る：数秒
python scripts/02_build_warehouse.py     # SQLで変換 → テスト → tableau_data/*.csv を書き出す
```

`02_build_warehouse.py` はデータ品質テストが1件でも失敗すると CSV を書き出さずに止まります。

## フォルダ構成

```
tableau_eg/
├── README.md
├── requirements.txt
├── scripts/
│   ├── 01_generate_raw.py        合成データ → datalake/raw
│   └── 02_build_warehouse.py     SQL実行 → テスト → CSV書き出し
├── seeds/                        参照テーブル（チャネル、店舗名の名寄せ表、受注ステータス）
├── sql/
│   ├── 01_staging/               stg_orders, stg_order_items, stg_customers, stg_products, stg_inventory
│   ├── 02_marts/                 fct_order_lines, mart_customer_rfm, mart_cohort_retention,
│   │                             mart_product_abc, mart_inventory_status, fct_inventory_daily
│   └── 03_tests/                 データ品質テスト（8本）
├── docs/
│   └── TABLEAU_GUIDE.md          Tableau での作り方（計算フィールド・画面構成）
├── datalake/raw/                 ※生成物
├── warehouse/ec_warehouse.duckdb ※生成物（DBeaver などのSQLクライアントでも開けます）
└── tableau_data/                 ※生成物（Tableau に読み込むCSV）
```

## 生データに入れてある「本番によくある汚れ」と、SQLでの対処

| 汚れ                                    | 対処しているSQL                                                                        |
| ------------------------------------- | -------------------------------------------------------------------------------- |
| 同じ受注が後日もう一度連携される（約2%、うち4割は返品にステータス変更） | `stg_orders` / `stg_order_items`：`_ingested_at` が最新の行を採用（`QUALIFY ROW_NUMBER()`） |
| 店舗名の表記ゆれ（「楽天市場」「楽天」「rakuten」など）       | `stg_orders`：`seeds/channel_mapping.csv` で名寄せ                                    |
| SKUの小文字・末尾の空白                         | `stg_order_items`：`UPPER(TRIM(sku))`                                             |
| 都道府県の表記ゆれ（「東京」「青森」）と欠損                | `stg_customers`：正式名称にそろえ、欠損は「不明」                                                 |
| 日時がUTCで保存されている                        | 各 staging：+9時間で日本時間に変換                                                           |
| 顧客マスタが複数時点のスナップショット（転居で住所が変わる）        | `stg_customers`：最新スナップショットを採用                                                    |

## Tableau に渡すテーブル（tableau_data/）

| ファイル                        | 粒度                 | 主な用途                        |
| --------------------------- | ------------------ | --------------------------- |
| `fct_order_lines.csv`       | 受注明細1行             | 経営サマリー、チャネル・カテゴリ別の売上と粗利、前年比 |
| `mart_customer_rfm.csv`     | 顧客1人               | RFMマトリクス、顧客セグメント            |
| `mart_cohort_retention.csv` | チャネル × 初回購入月 × 経過月 | リピート率のコホートヒートマップ            |
| `mart_product_abc.csv`      | SKU                | ABC分析（パレート図）、売上 × 粗利率の散布図   |
| `mart_inventory_status.csv` | SKU（最新日）           | 在庫日数、欠品・欠品リスク・過剰在庫の一覧       |
| `fct_inventory_daily.csv`   | 日付 × SKU           | 選んだSKUの在庫推移                 |

主な指標の定義:

- **売上（net_sales）**：出荷完了の受注のみ。キャンセル・返品は0として扱う
- **粗利（gross_profit）**：売上 − 原価 − チャネル手数料
- **初回購入・コホート月**：出荷完了の受注だけで判定（顧客IDはモールごとに別なので、チャネルをまたいだ名寄せはしない）
- **在庫日数**：現在庫 ÷ 直近28日の1日あたり出荷数
