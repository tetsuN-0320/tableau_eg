# Tableau での作り方（作品1：EC売上・顧客・在庫ダッシュボード）

## 0. データの接続

1. Tableau Public（デスクトップ版）を開き、［テキストファイル］から `tableau_data/fct_order_lines.csv` を開く
2. 同じフォルダの CSV が左側に並ぶので、**テーブルごとに別のデータソース**として追加する
   （データ → 新しいデータソース → 各CSV）。粒度が違うので、無理に結合しない
3. 日付列（`order_date`, `order_month`, `cohort_month`, `snapshot_date` など）が「日付」型になっているか確認する
4. チャネルの並び順は `channel_sort`、セグメントは `segment_order`、在庫判定は `inventory_status_order` で並べ替える

ダッシュボードの共通設定:
- サイズは固定 1200 × 800（さらにスマートフォン用レイアウトも作る）
- 色: チャネル4色を固定（全画面で同じ色）。強調は1色だけにする
- 各画面のタイトルは「問い」、右上に「この画面からわかること」を1〜2行で書く

---

## 1. 経営サマリー（データソース: fct_order_lines）

### パラメータ
- `p_期間（日）`：整数、リスト（30 / 90 / 365）、既定値 90。表示名は「直近30日」「直近90日」「直近12か月」

### 計算フィールド
```
// 最新日（データ全体の最終受注日）
[最新日] = { MAX([order_date]) }

// 当期・前年同期のフラグ
[当期] = [order_date] > [最新日] - [p_期間（日）] AND [order_date] <= [最新日]
[前年同期] = [order_date] > DATEADD('year', -1, [最新日]) - [p_期間（日）]
         AND [order_date] <= DATEADD('year', -1, [最新日])

[売上_当期]     = SUM(IF [当期] THEN [net_sales] END)
[売上_前年同期] = SUM(IF [前年同期] THEN [net_sales] END)
[売上_前年比]   = [売上_当期] / [売上_前年同期] - 1

[注文数_当期]   = COUNTD(IF [当期] AND [is_valid_sale] THEN [order_id] END)
[客単価_当期]   = [売上_当期] / [注文数_当期]
[粗利率_当期]   = SUM(IF [当期] THEN [gross_profit] END) / [売上_当期]
[新規顧客数_当期] = COUNTD(IF [当期] AND [is_first_order] THEN [customer_id] END)
```
前年同期の注文数・客単価・粗利率も同じ形で作り、前年比を出す。

### シート
- **KPIタイル ×5**：売上 / 注文数 / 客単価 / 粗利率 / 新規顧客数。大きな数字＋前年比（▲▼と色）
- **月次売上の推移**：列 `MONTH(order_date)`、行 `SUM(net_sales)`、色 `YEAR(order_date)`。今年だけ濃い色、過去年はグレー
- **チャネル構成比の推移**：列 `order_month`、行 `SUM(net_sales)` を「合計に対する割合」（表計算: 下へ）、色 `channel_name`、エリアチャート
- **カテゴリ × チャネルのヒートマップ**：粗利率で色分け

### アクション
- チャネルのグラフをクリック → 画面全体をそのチャネルで絞り込み（フィルターアクション）

---

## 2. 商品分析（データソース: mart_product_abc）

### シート
- **パレート図**：列 `sales_rank`（不連続）、行1 `SUM(net_sales_12m)`（棒、色 `abc_class`）、
  行2 `MAX(cumulative_share)`（線、二重軸）。70% と 90% に参照線
- **売上 × 粗利率の散布図**：列 `net_sales_12m`、行 `gross_margin_rate`、サイズ `units_12m`、色 `category`。
  縦横に平均の参照線を引き、4象限に「育てる」「主力」「見直す」「値上げ余地」などのラベル
- **ABC別の集計表**：SKU数 / 売上構成比 / 粗利構成比

ここで伝えたいこと: 「上位約2割の商品で売上の約8割」「売れているのに粗利率が低い商品がどれか」

---

## 3. 顧客分析（データソース: mart_customer_rfm、mart_cohort_retention）

### RFM マトリクス（mart_customer_rfm）
- 列 `r_score`、行 `f_score`（5 を上に）、色とラベル `COUNT(customer_id)`（またはCNTD）
- 横に**セグメント別の棒グラフ**：顧客数 と 累計購入額 `SUM(monetary)` を並べ、`segment_order` で並べ替え
- 「離反リスク」セグメントをクリック → 該当顧客の都道府県・チャネル内訳に絞り込み

### コホートヒートマップ（mart_cohort_retention）
```
[継続率] = SUM([active_customers]) / SUM([cohort_size])
```
- 行 `cohort_month`（月単位・不連続）、列 `months_since_first`、色とラベル `[継続率]`
- `months_since_first = 0` は常に100%なので、フィルターで除外すると見やすい
- フィルター `channel_name`：「自社ECはモールよりリピート率が高いか」を比較できる

---

## 4. 在庫（データソース: mart_inventory_status、fct_inventory_daily）

### 計算フィールド（mart_inventory_status）
```
// グラフが伸びすぎないよう、在庫日数の表示上限を180日にする
[在庫日数（表示用）] = MIN([days_of_cover], 180)
```

### シート
- **在庫日数の棒グラフ**：行 `product_name`、列 `[在庫日数（表示用）]`、色 `inventory_status`。
  14日 と 120日 に参照線。`abc_class` = A を先頭に並べる
- **要対応リスト**：`inventory_status` が「欠品」「欠品リスク」のSKU。ABC区分、在庫数、発注残、直近90日の欠品日数
- **ステータス別の在庫金額**：`SUM(inventory_value)` を状態別に（過剰在庫にどれだけお金が眠っているか）
- **在庫推移（fct_inventory_daily）**：列 `snapshot_date`、行 `SUM(on_hand_qty)`。
  上のリストで SKU をクリックすると、その商品の推移が出るようにフィルターアクションを設定（フィールド `sku` で対応付け）

ここで伝えたいこと: 「A商品なのに欠品リスクがあるもの」と「C商品なのに在庫が多すぎるもの」を一目で見つけられる

---

## 5. 仕上げ

- 最後に「このダッシュボードについて」画面を1枚: データの出どころ（架空・合成データ）、
  データの流れ（README の構成図を画像で）、使った技術（パラメータ、LOD、表計算、ダッシュボードアクション、SQLでの変換）
- Tableau Public の説明欄に GitHub のリンク（このフォルダの `scripts/` `sql/` を公開）を入れると、
  「データ基盤からBIまで一通りできる」ことが伝わる
- 公開前にスマートフォン用レイアウトを確認する
