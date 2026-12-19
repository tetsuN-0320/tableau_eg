"""
01_generate_raw.py
------------------------------------------------------------
架空のインテリア・生活雑貨EC事業者「Sample Living Store」の
生データ（raw層 / bronze層）を生成し、データレイク風のフォルダ構成
（Hiveパーティション形式のParquet）に書き出します。

本番のデータレイクによくある「汚れ」もあえて含めています。
  - 受注データの重複取り込み（再連携で同じ受注が後から再度届く。ステータスが変わっている場合あり）
  - 店舗名の表記ゆれ（「楽天市場」「楽天」「rakuten」など）
  - SKUコードの大文字小文字・空白の混入
  - 都道府県の表記ゆれ（「東京」「東京都」）と欠損
  - タイムスタンプはUTCで保存（日本時間への変換は変換層で行う）
  - 顧客マスタは複数時点のスナップショット（最新を採用する必要あり）

すべて乱数で作った架空のデータです。実在の企業・顧客・取引とは関係ありません。

使い方:
    python scripts/01_generate_raw.py              # datalake/raw に書き出し
    python scripts/01_generate_raw.py --dry-run    # 書き出さずに件数・概要だけ表示
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "datalake" / "raw"

START = pd.Timestamp("2024-01-01")
END = pd.Timestamp("2026-11-30")
SEED = 20261219

# ------------------------------------------------------------
# チャネル定義（seeds/channel_mapping.csv と表記をそろえること）
# ------------------------------------------------------------
CHANNELS = {
    #  code       base share, 年成長率, 生データ上の店舗名（表記ゆれ）と出現率, 顧客IDの接頭辞, 決済手段
    "rakuten": dict(share=0.38, growth=0.00, prefix="RK",
                    raw_names=(["楽天市場", "楽天", "rakuten"], [0.85, 0.10, 0.05]),
                    payments=(["クレジットカード", "楽天ペイ", "コンビニ払い", "代金引換"], [0.55, 0.30, 0.10, 0.05])),
    "amazon":  dict(share=0.27, growth=0.06, prefix="AZ",
                    raw_names=(["Amazon", "amazon.co.jp", "AMAZON"], [0.85, 0.10, 0.05]),
                    payments=(["クレジットカード", "Amazon Pay", "コンビニ払い"], [0.70, 0.20, 0.10])),
    "yahoo":   dict(share=0.15, growth=-0.04, prefix="YH",
                    raw_names=(["Yahoo!ショッピング", "Yahoo", "yahoo shopping"], [0.85, 0.10, 0.05]),
                    payments=(["PayPay", "クレジットカード", "コンビニ払い"], [0.55, 0.35, 0.10])),
    "own":     dict(share=0.20, growth=0.25, prefix="OW",
                    raw_names=(["自社EC", "本店", "Shopify"], [0.85, 0.10, 0.05]),
                    payments=(["クレジットカード", "Amazon Pay", "PayPay", "代金引換"], [0.60, 0.15, 0.15, 0.10])),
}
CH_CODES = list(CHANNELS)

# 受注ステータス（seeds/order_status.csv と対応）
STATUS_SHIPPED, STATUS_CANCELLED, STATUS_RETURNED = 50, 90, 95

# 需要のパラメータ
NEW_CUSTOMERS_PER_DAY = 60      # 開始時点の新規顧客数/日（季節要因を除く）
NEW_CUSTOMER_GROWTH = 0.18      # 新規獲得の年成長率
REPEAT_K = 0.0032               # リピートしやすさの係数
REPEAT_TAU = 120                # 前回購入からの経過日数による減衰（日）

WEEKDAY_FACTOR = np.array([1.05, 1.00, 1.00, 0.98, 0.94, 0.95, 1.10])  # 月〜日
MONTH_FACTOR = np.array([1.05, 0.85, 1.00, 0.95, 0.95, 0.95, 1.00, 0.90, 0.95, 0.95, 1.15, 1.35])
HOUR_WEIGHT = np.array([2, 1, .5, .3, .3, .5, 1, 2, 3, 3.5, 4, 4.5,
                        5, 4.5, 4, 3.8, 3.8, 4, 4.5, 5.5, 6.5, 7, 6.5, 4], dtype=float)

# ------------------------------------------------------------
# 商品カテゴリ
# ------------------------------------------------------------
CATEGORIES = {
    "キッチン": dict(n=40, price=(980, 6980), margin=0.48,
                   items=["保存容器", "まな板", "ケトル", "フライパン", "計量スプーン", "水切りかご", "調味料ボトル", "ランチボックス"],
                   adjs=["ステンレス", "木製", "耐熱ガラス", "抗菌", "スリム", "ホーロー"]),
    "収納": dict(n=35, price=(1280, 9800), margin=0.42,
               items=["収納ボックス", "ハンガーラック", "ファイルケース", "引き出しユニット", "ランドリーバスケット", "吊り下げ収納"],
               adjs=["スタッキング", "折りたたみ", "大容量", "スリム", "キャスター付き", "布製"]),
    "インテリア": dict(n=35, price=(1980, 14800), margin=0.50,
                  items=["クッション", "ラグ", "フロアランプ", "壁掛け時計", "フラワーベース", "ミラー"],
                  adjs=["北欧風", "ナチュラル", "ヴィンテージ", "モダン", "リネン", "オーバル"]),
    "寝具": dict(n=30, price=(1980, 12800), margin=0.45,
               items=["掛け布団カバー", "枕", "ブランケット", "敷きパッド", "毛布"],
               adjs=["ふんわり", "ホテル仕様", "接触冷感", "あったか", "綿100%", "洗える"]),
    "バス・トイレ": dict(n=30, price=(680, 4980), margin=0.46,
                   items=["バスタオル", "バスマット", "ソープディスペンサー", "風呂いす", "トイレマット"],
                   adjs=["今治産", "速乾", "珪藻土", "抗菌", "ホテル仕様", "ナチュラル"]),
    "生活雑貨": dict(n=30, price=(580, 4980), margin=0.52,
                 items=["エコバッグ", "折りたたみ傘", "ルームスリッパ", "アロマディフューザー", "ティッシュケース", "掃除ブラシ"],
                 adjs=["撥水", "軽量", "コンパクト", "ナチュラル", "レザー調", "北欧風"]),
}
COLORS = ["ホワイト", "グレー", "ベージュ", "ネイビー", "ブラック", "グリーン"]
CATEGORY_SEASON = {  # 月別の売れ行き係数（1月〜12月）
    "寝具": np.array([1.5, 1.3, 1.0, 0.9, 0.85, 0.75, 0.7, 0.75, 0.95, 1.2, 1.5, 1.6]),
    "バス・トイレ": np.array([1, 1, 1, 1, 1.05, 1.1, 1.15, 1.15, 1, 1, 1, 1]),
}

# 都道府県と人口（万人、概数）
PREFECTURES = {
    "北海道": 510, "青森県": 120, "岩手県": 117, "宮城県": 226, "秋田県": 93, "山形県": 104, "福島県": 179,
    "茨城県": 284, "栃木県": 191, "群馬県": 191, "埼玉県": 733, "千葉県": 627, "東京都": 1408, "神奈川県": 923,
    "新潟県": 214, "富山県": 102, "石川県": 111, "福井県": 75, "山梨県": 80, "長野県": 202, "岐阜県": 194,
    "静岡県": 355, "愛知県": 748, "三重県": 174, "滋賀県": 140, "京都府": 254, "大阪府": 878, "兵庫県": 537,
    "奈良県": 130, "和歌山県": 90, "鳥取県": 54, "島根県": 65, "岡山県": 186, "広島県": 275, "山口県": 131,
    "徳島県": 70, "香川県": 93, "愛媛県": 131, "高知県": 67, "福岡県": 510, "佐賀県": 80, "長崎県": 128,
    "熊本県": 172, "大分県": 111, "宮崎県": 105, "鹿児島県": 156, "沖縄県": 147,
}
AGE_BANDS = (["20代", "30代", "40代", "50代", "60代以上"], [0.15, 0.25, 0.27, 0.20, 0.13])


# ============================================================
# 商品マスタ
# ============================================================
def build_products(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    cat_codes = {"キッチン": "K", "収納": "S", "インテリア": "I", "寝具": "B", "バス・トイレ": "T", "生活雑貨": "G"}
    for cat, spec in CATEGORIES.items():
        combos = [(a, i, c) for a in spec["adjs"] for i in spec["items"] for c in COLORS]
        picks = rng.choice(len(combos), size=spec["n"], replace=False)
        for k, idx in enumerate(picks, start=1):
            adj, item, color = combos[idx]
            lo, hi = spec["price"]
            price = int(np.round(rng.uniform(lo, hi) / 100) * 100 - 20)  # 2,980円のような価格
            margin = float(np.clip(rng.normal(spec["margin"], 0.07), 0.18, 0.70))
            rows.append(dict(sku=f"SL-{cat_codes[cat]}-{k:04d}", product_name=f"{adj}{item}（{color}）",
                             category=cat, list_price=price, unit_cost=int(round(price * (1 - margin)))))
    df = pd.DataFrame(rows)

    # 発売日: 8割は期間開始前から販売、2割は期間中に新発売
    n = len(df)
    is_new = rng.random(n) < 0.20
    launch = np.where(
        is_new,
        rng.integers(30, (END - START).days - 60, n),
        -rng.integers(30, 900, n),
    )
    df["launch_date"] = [START + pd.Timedelta(days=int(d)) for d in launch]
    df["is_active"] = True

    # 人気度（ジップの法則: 一部の商品に売上が集中する＝ABC分析で差が出る）
    ranks = rng.permutation(n) + 1
    df["popularity"] = 1.0 / ranks ** 1.05
    return df


# ============================================================
# 日別の需要要因（季節性・セールイベント）
# ============================================================
def build_calendar(days: pd.DatetimeIndex) -> tuple[np.ndarray, dict, dict]:
    season = WEEKDAY_FACTOR[days.weekday] * MONTH_FACTOR[days.month - 1]
    event = {c: np.ones(len(days)) for c in CH_CODES}
    is_sale = {c: np.zeros(len(days), dtype=bool) for c in CH_CODES}

    def mark(c, start, end, factor):
        m = (days >= pd.Timestamp(start)) & (days <= pd.Timestamp(end))
        event[c][m] *= factor
        is_sale[c][m] = True

    # 楽天: 大型セール（3・6・9・12月の上旬、日付は架空）と「5と0のつく日」
    for y in (2024, 2025, 2026):
        for mth in (3, 6, 9, 12):
            mark("rakuten", f"{y}-{mth:02d}-04", f"{y}-{mth:02d}-10", 2.0)
    m50 = (days.day % 5 == 0)
    event["rakuten"][m50] *= 1.3
    # Amazon: 夏の大型セールと年末セール（日付は架空）
    for s, e in [("2024-07-16", "2024-07-17"), ("2025-07-08", "2025-07-11"), ("2026-07-14", "2026-07-15")]:
        mark("amazon", s, e, 2.5)
    for s, e in [("2024-11-29", "2024-12-06"), ("2025-11-24", "2025-12-01"), ("2026-11-27", "2026-12-04")]:
        mark("amazon", s, e, 1.6)
        mark("own", s, e, 1.5)
    # Yahoo!: 5のつく日
    m5 = np.isin(days.day, [5, 15, 25])
    event["yahoo"][m5] *= 1.5
    is_sale["yahoo"][m5] = True
    return season, event, is_sale


# ============================================================
# 受注・顧客
# ============================================================
def simulate_orders(rng, days, season, event):
    nd = len(days)
    years = np.arange(nd) / 365.25
    raw_share = np.vstack([CHANNELS[c]["share"] * (1 + CHANNELS[c]["growth"]) ** years for c in CH_CODES])
    share = raw_share / raw_share.sum(axis=0)
    new_base = NEW_CUSTOMERS_PER_DAY * (1 + NEW_CUSTOMER_GROWTH) ** years

    cap = 200_000
    pools = {c: dict(prop=np.zeros(cap), last=np.zeros(cap, dtype=np.int64), first=np.zeros(cap, dtype=np.int64), n=0)
             for c in CH_CODES}
    rec_day, rec_ch, rec_cust = [], [], []

    for t in range(nd):
        for ci, c in enumerate(CH_CODES):
            S = season[t] * event[c][t]
            pool = pools[c]
            n = pool["n"]
            # リピート購入
            if n:
                gap = t - pool["last"][:n]
                w = pool["prop"][:n] * np.exp(-gap / REPEAT_TAU) * (gap >= 3)
                ws = w.sum()
                if ws > 0:
                    n_rep = min(rng.poisson(REPEAT_K * S * ws), int((w > 0).sum()))
                    if n_rep:
                        idx = rng.choice(n, size=n_rep, replace=False, p=w / ws)
                        pool["last"][idx] = t
                        rec_day.append(np.full(n_rep, t)); rec_ch.append(np.full(n_rep, ci)); rec_cust.append(idx)
            # 新規購入（＝新規顧客）
            n_new = rng.poisson(new_base[t] * share[ci, t] * S)
            if n_new:
                idx = np.arange(n, n + n_new)
                # リピート傾向: ほぼ1回きり / 普通 / 優良 の3層
                tier = rng.choice(3, size=n_new, p=[0.55, 0.30, 0.15])
                pool["prop"][idx] = np.array([0.2, 1.0, 2.2])[tier] * rng.lognormal(0, 0.25, n_new)
                pool["last"][idx] = t
                pool["first"][idx] = t
                pool["n"] = n + n_new
                rec_day.append(np.full(n_new, t)); rec_ch.append(np.full(n_new, ci)); rec_cust.append(idx)

    orders = pd.DataFrame({
        "day": np.concatenate(rec_day),
        "ch": np.concatenate(rec_ch),
        "cust_local": np.concatenate(rec_cust),
    })
    return orders, pools


def build_customers(rng, pools, days):
    prefs = list(PREFECTURES)
    pw = np.array(list(PREFECTURES.values()), dtype=float); pw /= pw.sum()
    frames = []
    for c in CH_CODES:
        p = pools[c]; n = p["n"]
        frames.append(pd.DataFrame({
            "customer_id": [f"{CHANNELS[c]['prefix']}-{i + 1:06d}" for i in range(n)],
            "channel_code": c,
            "prefecture": rng.choice(prefs, size=n, p=pw),
            "age_band": rng.choice(AGE_BANDS[0], size=n, p=AGE_BANDS[1]),
            "registered_at": days[p["first"][:n]] + pd.to_timedelta(rng.integers(0, 86400, n), unit="s"),
        }))
    return pd.concat(frames, ignore_index=True)


def build_order_lines(rng, orders, products, days, is_sale):
    """受注ごとに明細行（商品・数量・価格）を作る"""
    n_lines = np.minimum(rng.geometric(0.6, len(orders)), 5)
    lines = orders.loc[orders.index.repeat(n_lines)].copy()
    lines["line_no"] = lines.groupby(level=0).cumcount() + 1
    lines["order_idx"] = lines.index
    lines = lines.reset_index(drop=True)

    # 商品の選択: 人気度 × 発売済みか × カテゴリの季節性
    prod = products.reset_index(drop=True)
    launch_day = ((prod["launch_date"] - START).dt.days).to_numpy()
    pop = prod["popularity"].to_numpy()
    cat_season = np.vstack([CATEGORY_SEASON.get(cat, np.ones(12)) for cat in prod["category"]])  # (nsku, 12)

    line_day = lines["day"].to_numpy()
    line_month = days.month.to_numpy()[line_day] - 1
    n_active = np.searchsorted(np.sort(launch_day), line_day, side="right")
    sku_idx = np.empty(len(lines), dtype=np.int64)
    key = n_active * 100 + line_month
    for k in np.unique(key):
        m = key == k
        d = line_day[m][0]; mon = line_month[m][0]
        w = pop * (launch_day <= d) * cat_season[:, mon]
        sku_idx[m] = rng.choice(len(prod), size=int(m.sum()), p=w / w.sum())
    lines["sku"] = prod["sku"].to_numpy()[sku_idx]
    lines["list_price"] = prod["list_price"].to_numpy()[sku_idx]
    lines["quantity"] = rng.choice([1, 2, 3], size=len(lines), p=[0.80, 0.15, 0.05])

    # 値引き: セール日は多くの商品が10〜20%オフ、それ以外は一部のみ
    sale_flag = np.zeros(len(lines), dtype=bool)
    for ci, c in enumerate(CH_CODES):
        m = lines["ch"].to_numpy() == ci
        sale_flag[m] = is_sale[c][line_day[m]]
    r = rng.random(len(lines))
    disc = np.where(sale_flag & (r < 0.55), rng.choice([0.10, 0.15, 0.20], len(lines)),
                    np.where(~sale_flag & (r < 0.06), 0.10, 0.0))
    lines["unit_price"] = (np.round(lines["list_price"] * (1 - disc) / 10) * 10).astype(int)
    return lines


# ============================================================
# 在庫（日次スナップショット）
# ============================================================
def simulate_inventory(rng, lines, orders_status, products, days):
    nd, ns = len(days), len(products)
    sku_pos = {s: i for i, s in enumerate(products["sku"])}
    valid = orders_status[lines["order_idx"].to_numpy()] != STATUS_CANCELLED
    D = np.zeros((nd, ns))
    np.add.at(D, (lines["day"].to_numpy()[valid], lines["sku"].map(sku_pos).to_numpy()[valid]),
              lines["quantity"].to_numpy()[valid])

    launch_day = np.maximum(((products["launch_date"] - START).dt.days).to_numpy(), 0)
    lead = rng.choice([7, 14, 21, 35], size=ns, p=[0.30, 0.35, 0.20, 0.15])
    r = rng.random(ns)
    safety = np.where(r < 0.15, rng.integers(0, 3, ns), rng.integers(7, 15, ns))      # 15%は欠品しがちな設定
    cover = np.where(rng.random(ns) < 0.12, rng.integers(120, 200, ns), rng.integers(30, 60, ns))  # 12%は過剰発注

    csum = np.vstack([np.zeros(ns), np.cumsum(D, axis=0)])
    arrivals = np.zeros((nd + 60, ns))
    on_hand = np.zeros(ns); on_order = np.zeros(ns)
    started = np.zeros(ns, dtype=bool)
    oh_hist = np.zeros((nd, ns)); oo_hist = np.zeros((nd, ns))

    for t in range(nd):
        # 発売日に初回入荷（発売後28日の需要見込み × 60日分）
        start_now = (~started) & (launch_day <= t)
        if start_now.any():
            cols = np.arange(ns)
            fwd = (csum[np.minimum(launch_day + 28, nd), cols] - csum[launch_day, cols]) / 28.0
            on_hand[start_now] = np.ceil(fwd[start_now] * 60) + 5
            started |= start_now
        on_hand += arrivals[t]; on_order -= arrivals[t]
        on_hand = np.maximum(on_hand - D[t], 0)
        lo = np.maximum(t - 27, launch_day)
        span = np.maximum(t + 1 - lo, 1)
        avg = (csum[t + 1] - csum[lo, np.arange(ns)]) / span
        rop = avg * (lead + safety)
        need = started & (on_hand + on_order < rop) & (avg > 0)
        if need.any():
            qty = np.ceil(avg[need] * cover[need])
            arrivals[t + lead[need], np.where(need)[0]] += qty
            on_order[need] += qty
        oh_hist[t] = on_hand; oo_hist[t] = on_order

    tt, ss = np.nonzero(np.ones((nd, ns), dtype=bool))
    keep = tt >= launch_day[ss]
    tt, ss = tt[keep], ss[keep]
    inv = pd.DataFrame({
        "snapshot_date": days[tt],
        "warehouse_code": "WH-TOKYO-01",
        "sku": products["sku"].to_numpy()[ss],
        "on_hand_qty": oh_hist[tt, ss].astype(int),
        "on_order_qty": oo_hist[tt, ss].astype(int),
    })
    # 倉庫システムからの連携: 翌日 05:00 JST（=前日 20:00 UTC）に取り込み
    inv["_ingested_at"] = inv["snapshot_date"] + pd.Timedelta(hours=20)
    return inv


# ============================================================
# raw層の形に整える（汚れを入れる）
# ============================================================
def to_raw(rng, orders, lines, customers, products, days):
    # --- 受注ヘッダ ---
    o = orders.copy()
    o["channel_code"] = [CH_CODES[i] for i in o["ch"]]
    secs = rng.integers(0, 3600, len(o))
    hours = rng.choice(24, size=len(o), p=HOUR_WEIGHT / HOUR_WEIGHT.sum())
    o["order_ts_jst"] = days[o["day"].to_numpy()] + pd.to_timedelta(hours * 3600 + secs, unit="s")
    o = o.sort_values("order_ts_jst").reset_index()
    o["order_id"] = [f"SO{i + 1:09d}" for i in range(len(o))]
    o["customer_id"] = [f"{CHANNELS[c]['prefix']}-{i + 1:06d}" for c, i in zip(o["channel_code"], o["cust_local"])]
    o["shop_name"] = ""
    o["payment_method"] = ""
    for c in CH_CODES:
        m = o["channel_code"] == c
        names, p = CHANNELS[c]["raw_names"]; o.loc[m, "shop_name"] = rng.choice(names, m.sum(), p=p)
        pays, p = CHANNELS[c]["payments"]; o.loc[m, "payment_method"] = rng.choice(pays, m.sum(), p=p)
    o["status_code"] = rng.choice([STATUS_SHIPPED, STATUS_CANCELLED, STATUS_RETURNED], len(o), p=[0.955, 0.025, 0.020])

    # 明細と受注番号をつなぐ
    idx_to_id = pd.Series(o["order_id"].to_numpy(), index=o["index"].to_numpy())
    li = lines.copy()
    li["order_id"] = idx_to_id.loc[li["order_idx"].to_numpy()].to_numpy()
    subtotal = (li["unit_price"] * li["quantity"]).groupby(li["order_id"]).sum()
    o["shipping_fee"] = np.where(o["order_id"].map(subtotal).to_numpy() >= 3980, 0, 550)

    o["order_ts_utc"] = o["order_ts_jst"] - pd.Timedelta(hours=9)
    ingest_jst = o["order_ts_jst"].dt.normalize() + pd.Timedelta(days=1, hours=3)   # 翌日03:00に連携
    o["_ingested_at"] = ingest_jst - pd.Timedelta(hours=9)
    o["_source_file"] = "oms_orders_" + ingest_jst.dt.strftime("%Y%m%d") + ".csv"
    o["_order_month_jst"] = o["order_ts_jst"].dt.to_period("M")

    # 重複取り込み: 2%の受注が後日もう一度届く（うち4割は返品にステータス変更）
    dup = o.sample(frac=0.02, random_state=SEED).copy()
    delay = pd.to_timedelta(rng.integers(1, 21, len(dup)), unit="D")
    dup["_ingested_at"] = dup["_ingested_at"] + delay
    dup["_source_file"] = "oms_orders_" + (dup["_ingested_at"] + pd.Timedelta(hours=9)).dt.strftime("%Y%m%d") + ".csv"
    change = (dup["status_code"] == STATUS_SHIPPED) & (rng.random(len(dup)) < 0.4)
    dup.loc[change, "status_code"] = STATUS_RETURNED
    raw_orders = pd.concat([o, dup], ignore_index=True)

    order_cols = ["order_id", "shop_name", "customer_id", "order_ts_utc", "status_code", "payment_method",
                  "shipping_fee", "_ingested_at", "_source_file", "_order_month_jst"]
    raw_orders = raw_orders[order_cols]

    # --- 受注明細 ---
    meta = o.set_index("order_id")[["_ingested_at", "_source_file", "_order_month_jst"]]
    li = li.join(meta, on="order_id")
    sku = li["sku"].copy()
    r = rng.random(len(li))
    sku[r < 0.010] = sku[r < 0.010].str.lower()
    sku[(r >= 0.010) & (r < 0.015)] = sku[(r >= 0.010) & (r < 0.015)] + " "
    li["sku"] = sku
    dup_meta = dup.set_index("order_id")[["_ingested_at", "_source_file"]]
    li_dup = li[li["order_id"].isin(dup_meta.index)].drop(columns=["_ingested_at", "_source_file"]).join(dup_meta, on="order_id")
    raw_lines = pd.concat([li, li_dup], ignore_index=True)[
        ["order_id", "line_no", "sku", "quantity", "list_price", "unit_price", "_ingested_at", "_source_file", "_order_month_jst"]]

    # --- 顧客マスタ（2時点のスナップショット） ---
    def dirty_pref(s: pd.Series) -> pd.Series:
        s = s.copy()
        r = rng.random(len(s))
        short = {"東京都": "東京", "大阪府": "大阪", "京都府": "京都"}
        m = r < 0.05
        s[m] = s[m].map(lambda p: short.get(p, p[:-1] if p.endswith("県") else p))
        s[(r >= 0.05) & (r < 0.07)] = None
        return s

    snap_new = customers.drop(columns=["channel_code"]).copy()
    snap_new["prefecture"] = dirty_pref(snap_new["prefecture"])
    snap_new["snapshot_date"] = END.date()
    cutoff = pd.Timestamp("2025-12-31 23:59:59")
    snap_old = customers[customers["registered_at"] <= cutoff].drop(columns=["channel_code"]).copy()
    moved = rng.random(len(snap_old)) < 0.03   # 3%は以前の住所（その後に転居）
    snap_old.loc[moved, "prefecture"] = rng.choice(list(PREFECTURES), moved.sum())
    snap_old["prefecture"] = dirty_pref(snap_old["prefecture"])
    snap_old["snapshot_date"] = cutoff.date()
    raw_customers = pd.concat([snap_old, snap_new], ignore_index=True)
    raw_customers["registered_at"] = raw_customers["registered_at"] - pd.Timedelta(hours=9)  # UTCで保存
    raw_customers = raw_customers.rename(columns={"registered_at": "registered_at_utc"})

    # --- 商品マスタ ---
    raw_products = products.drop(columns=["popularity"]).copy()
    raw_products["launch_date"] = raw_products["launch_date"].dt.date
    raw_products["snapshot_date"] = END.date()

    return raw_orders, raw_lines, raw_customers, raw_products, o


# ============================================================
# 書き出し（Hiveパーティション形式）
# ============================================================
def _to_parquet(df: pd.DataFrame, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False, coerce_timestamps="us", allow_truncated_timestamps=True)


def write_monthly(df: pd.DataFrame, name: str, month_col: str, prefix: str):
    for period, g in df.groupby(month_col):
        part = RAW / name / f"year={period.year}" / f"month={period.month:02d}"
        _to_parquet(g.drop(columns=[month_col]), part / f"{prefix}_{period.year}{period.month:02d}.parquet")


def write_snapshots(df: pd.DataFrame, name: str):
    for snap, g in df.groupby("snapshot_date"):
        part = RAW / name / f"snapshot_date={snap}"
        _to_parquet(g.drop(columns=["snapshot_date"]), part / f"{name}.parquet")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="書き出さずに概要だけ表示")
    args = ap.parse_args()

    rng = np.random.default_rng(SEED)
    days = pd.date_range(START, END, freq="D")
    print(f"期間: {START.date()} 〜 {END.date()}（{len(days)}日）")

    products = build_products(rng)
    season, event, is_sale = build_calendar(days)
    print("受注をシミュレーション中…")
    orders, pools = simulate_orders(rng, days, season, event)
    customers = build_customers(rng, pools, days)
    lines = build_order_lines(rng, orders, products, days, is_sale)
    raw_orders, raw_lines, raw_customers, raw_products, o_clean = to_raw(rng, orders, lines, customers, products, days)

    # 在庫は「受注のステータス」を見て出荷数を数える（キャンセルは出荷しない）
    status_by_idx = np.empty(len(orders), dtype=int)
    status_by_idx[o_clean["index"].to_numpy()] = o_clean["status_code"].to_numpy()
    print("在庫をシミュレーション中…")
    inventory = simulate_inventory(rng, lines, status_by_idx, products, days)
    inventory["_snapshot_month"] = inventory["snapshot_date"].dt.to_period("M")
    inventory["snapshot_date"] = inventory["snapshot_date"].dt.date

    # 概要
    sales = (lines["unit_price"] * lines["quantity"]).sum()
    print(f"顧客数: {len(customers):,} / 受注数: {len(orders):,}（生データ {len(raw_orders):,} 行、重複込み）")
    print(f"明細行: {len(lines):,}（生データ {len(raw_lines):,} 行） / 商品数: {len(products)}")
    print(f"在庫スナップショット: {len(inventory):,} 行 / 売上合計（キャンセル等含む）: {sales / 1e8:.2f} 億円")

    if args.dry_run:
        return orders, lines, customers, products, inventory, raw_orders, raw_lines, raw_customers, o_clean

    if RAW.exists():
        shutil.rmtree(RAW)
    write_monthly(raw_orders, "orders", "_order_month_jst", "orders")
    write_monthly(raw_lines, "order_items", "_order_month_jst", "order_items")
    write_monthly(inventory, "inventory_snapshots", "_snapshot_month", "inventory")
    write_snapshots(raw_customers, "customers")
    write_snapshots(raw_products, "products")
    print(f"書き出し完了: {RAW}")


if __name__ == "__main__":
    main()
