"""老莫分析師全指標訊號表：交叉比對主流比特幣判斷框架。

設計原則（Mo 2026-12-16 鐵則）：
- 某指標當下讀不到、或數據超過新鮮度門檻，就標「未驗證/過期」並從結論排除。
- 絕不拿舊快取、舊集數字或推估值冒充當下數據。每格必標數據時間戳與來源。
- 缺口太多（新鮮類別 < 4 類或新鮮指標 < 60%）時不下方向判斷，明說數據不足。
- 結論只能來自新鮮查證數據的交叉比對：至少 3 類訊號同向才給方向，
  背離必須逐項列出，信心依一致程度與缺口調整，並給改判條件。

指標登記冊（定義、判讀區間、來源、授權）見 docs/LAOMO_INDICATOR_REGISTRY.md。
本模組只用標準函式庫，可在 GitHub Actions 直接執行：
    python -m data.laomo_signals --out cache/laomo_signal_table.json --md cache/laomo_signal_table.md
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept": "application/json,text/html,*/*"}

# 新鮮度門檻（小時）：超過視同讀不到。依數據本身更新頻率訂定。
FRESH_HOURS = {
    "intraday": 2,        # 現價、資金費率、未平倉量
    "daily_market": 36,   # 日線衍生指標、恐懼貪婪
    "onchain_daily": 96,  # 鏈上日數據（CoinMetrics/BGeometrics 有 1-2 天發布延遲）
    "etf": 120,           # ETF 流向（美股交易日 + 週末）
    "stablecoin": 72,
    "macro_market": 120,  # 美股/殖利率/美元/黃金/VIX（週末休市）
    "macro_monthly": 24 * 50,  # M2/CPI 等月頻
    "macro_weekly": 24 * 14,   # 逆回購/聯準會資產負債表週頻
}

CATEGORIES = {
    "A_price": "價格/技術結構",
    "B_onchain": "鏈上估值與籌碼",
    "C_derivatives": "衍生品/槓桿",
    "D_flows": "資金面（ETF/穩定幣/交易所）",
    "E_sentiment": "情緒",
    "F_macro": "宏觀/傳統市場",
    "G_celebrity": "名人影響（人工查證）",
}


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _get_json(url, timeout=20):
    return json.loads(_get(url, timeout).decode("utf-8", "replace"))


def _ts(epoch_seconds):
    return datetime.fromtimestamp(float(epoch_seconds), tz=timezone.utc)


def _parse_date(text):
    text = str(text).strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


class Signal:
    """一格訊號：值、時間戳、來源、新鮮度、判讀、方向分數。"""

    def __init__(self, key, name, category, fresh_kind):
        self.key = key
        self.name = name
        self.category = category
        self.fresh_kind = fresh_kind
        self.value = None          # 顯示用字串
        self.numeric = None
        self.as_of = None          # datetime (UTC)
        self.source = None
        self.reading = None        # 判讀一句話
        self.bias = None           # -2 強空 .. +2 強多（對 BTC 中期方向）；None=不計分
        self.error = None

    @property
    def fresh(self):
        if self.as_of is None or self.error:
            return False
        limit = timedelta(hours=FRESH_HOURS[self.fresh_kind])
        return datetime.now(timezone.utc) - self.as_of <= limit

    @property
    def status(self):
        if self.error:
            return "未驗證（讀不到）"
        if not self.fresh:
            return "過期（排除）"
        return "新鮮"

    def to_dict(self):
        return {
            "key": self.key, "name": self.name, "category": self.category,
            "value": self.value, "numeric": self.numeric,
            "as_of": self.as_of.isoformat() if self.as_of else None,
            "fresh_limit_hours": FRESH_HOURS[self.fresh_kind],
            "status": self.status, "source": self.source,
            "reading": self.reading,
            "bias": self.bias if self.fresh else None,
            "error": self.error,
        }


def _signal(signals, key, name, category, fresh_kind, fn):
    sig = Signal(key, name, category, fresh_kind)
    try:
        fn(sig)
        if sig.value is None:
            raise ValueError("no value returned")
    except Exception as exc:  # 讀不到就明說，絕不補舊值
        sig.error = f"{type(exc).__name__}: {exc}"
        sig.value = None
        sig.bias = None
    signals.append(sig)
    return sig


def _sma(values, period):
    if len(values) < period:
        return None
    return sum(values[-period:]) / period


def _rsi(closes, period=14):
    if len(closes) < period + 1:
        return None
    gains = losses = 0.0
    for i in range(-period, 0):
        diff = closes[i] - closes[i - 1]
        gains += max(diff, 0.0)
        losses += max(-diff, 0.0)
    if losses == 0:
        return 100.0
    rs = (gains / period) / (losses / period)
    return 100 - 100 / (1 + rs)


def _clamp_bias(x):
    return max(-2.0, min(2.0, round(float(x), 2)))


# ---------------------------------------------------------------- A 價格/技術
def fetch_price_signals(signals):
    daily = _get_json("https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1d&limit=1000")
    weekly = _get_json("https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1w&limit=500")
    d_close = [float(k[4]) for k in daily]
    w_close = [float(k[4]) for k in weekly]
    price = d_close[-1]
    as_of = _ts(daily[-1][0] / 1000)

    def spot(sig):
        chg1 = (d_close[-1] / d_close[-2] - 1) * 100
        chg7 = (d_close[-1] / d_close[-8] - 1) * 100
        chg30 = (d_close[-1] / d_close[-31] - 1) * 100
        sig.value = f"${price:,.0f}（24h {chg1:+.1f}% / 7d {chg7:+.1f}% / 30d {chg30:+.1f}%）"
        sig.numeric = price
        sig.as_of = datetime.now(timezone.utc)
        sig.source = "Binance Vision 公開 K 線（現貨）"
        sig.reading = "價格位置與近期動能，本身不單獨下結論"
        sig.bias = _clamp_bias(chg30 / 25.0)
    _signal(signals, "btc_price", "BTC 現價與漲跌", "A_price", "intraday", spot)

    for period, label in [(20, "20 週均線"), (50, "50 週均線"), (200, "200 週均線")]:
        def weekly_ma(sig, period=period, label=label):
            ma = _sma(w_close, period)
            if ma is None:
                raise ValueError(f"週線樣本不足 {period} 週")
            dev = (price / ma - 1) * 100
            sig.value = f"${ma:,.0f}（現價偏離 {dev:+.1f}%）"
            sig.numeric = ma
            sig.as_of = datetime.now(timezone.utc)  # 本週 K 線進行中，值含當下價格
            sig.source = "Binance Vision 週 K 線自算（含本週進行中 K 線）"
            if period == 200:
                sig.reading = "歷史熊市底部區參考線；跌破代表深度熊市、站回代表修復" if dev < 0 else "站上 200W，長線結構未破"
                sig.bias = _clamp_bias(dev / 20.0)
            elif period == 50:
                sig.reading = "牛熊分界參考；上方偏多、下方偏空"
                sig.bias = _clamp_bias(dev / 25.0)
            else:
                sig.reading = "中期趨勢線；上方動能偏強、下方偏弱"
                sig.bias = _clamp_bias(dev / 15.0)
        _signal(signals, f"ma_{period}w", label, "A_price", "daily_market", weekly_ma)

    def dma200(sig):
        ma = _sma(d_close, 200)
        dev = (price / ma - 1) * 100
        sig.value = f"${ma:,.0f}（偏離 {dev:+.1f}%）"
        sig.numeric = ma
        sig.as_of = as_of
        sig.source = "Binance Vision 日 K 線自算"
        sig.reading = "200 日均線：機構常用趨勢分界"
        sig.bias = _clamp_bias(dev / 20.0)
    _signal(signals, "ma_200d", "200 日均線", "A_price", "daily_market", dma200)

    def mayer(sig):
        ma = _sma(d_close, 200)
        mult = price / ma
        sig.value = f"{mult:.2f}"
        sig.numeric = round(mult, 3)
        sig.as_of = as_of
        sig.source = "自算（現價 / 200DMA）"
        if mult < 0.6:
            sig.reading, sig.bias = "歷史極端低估區（<0.6，多見於熊市末段）", 2.0
        elif mult < 0.8:
            sig.reading, sig.bias = "低估區（0.6–0.8）", 1.2
        elif mult < 1.0:
            sig.reading, sig.bias = "200 日線下方（0.8–1.0）", 0.3
        elif mult < 1.5:
            sig.reading, sig.bias = "正常偏強（1.0–1.5）", 0.2
        elif mult < 2.4:
            sig.reading, sig.bias = "偏熱（1.5–2.4）", -0.8
        else:
            sig.reading, sig.bias = "歷史泡沫區（>2.4）", -2.0
    _signal(signals, "mayer", "Mayer Multiple", "A_price", "daily_market", mayer)

    def pi_cycle(sig):
        ma111 = _sma(d_close, 111)
        ma350x2 = _sma(d_close, 350) * 2
        gap = (ma111 / ma350x2 - 1) * 100
        sig.value = f"111DMA ${ma111:,.0f} vs 350DMA×2 ${ma350x2:,.0f}（差距 {gap:+.1f}%）"
        sig.numeric = round(gap, 2)
        sig.as_of = as_of
        sig.source = "自算（Pi Cycle Top 模型）"
        sig.reading = "111DMA 上穿 350DMA×2 歷史上接近週期頂；距離越遠離頂越遠"
        sig.bias = 0.8 if gap < -30 else (0.2 if gap < -5 else -1.5)
    _signal(signals, "pi_cycle", "Pi Cycle（111DMA vs 350DMA×2）", "A_price", "daily_market", pi_cycle)

    def cross(sig):
        ma50, ma200 = _sma(d_close, 50), _sma(d_close, 200)
        state = "黃金交叉狀態（50>200）" if ma50 > ma200 else "死亡交叉狀態（50<200）"
        sig.value = f"50DMA ${ma50:,.0f} / 200DMA ${ma200:,.0f}，{state}"
        sig.as_of = as_of
        sig.source = "自算"
        sig.reading = "中期趨勢方向的粗判，落後指標"
        sig.bias = 0.7 if ma50 > ma200 else -0.7
    _signal(signals, "golden_death_cross", "黃金/死亡交叉（50/200DMA）", "A_price", "daily_market", cross)

    def rsi_w(sig):
        val = _rsi(w_close, 14)
        sig.value = f"{val:.1f}"
        sig.numeric = round(val, 1)
        sig.as_of = datetime.now(timezone.utc)
        sig.source = "Binance Vision 週 K 線自算（含本週進行中 K 線）"
        if val < 30:
            sig.reading, sig.bias = "週線超賣（<30，歷史底部區常見）", 1.2
        elif val < 45:
            sig.reading, sig.bias = "偏弱（30–45）", -0.3
        elif val <= 60:
            sig.reading, sig.bias = "中性（45–60）", 0.0
        elif val <= 70:
            sig.reading, sig.bias = "偏強（60–70）", 0.4
        else:
            sig.reading, sig.bias = "週線超買（>70，頂部風險）", -1.2
    _signal(signals, "rsi_weekly", "RSI（週線 14）", "A_price", "daily_market", rsi_w)
    return price


# ---------------------------------------------------------------- B 鏈上
def _coinmetrics(metrics, page_size=5, start=None):
    url = ("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
           f"?assets=btc&metrics={metrics}&frequency=1d&page_size={page_size}")
    if start:
        url += f"&start_time={start}"
    rows = _get_json(url, timeout=30).get("data") or []
    if not rows:
        raise ValueError(f"CoinMetrics {metrics} 無資料")
    return rows


def _bgeometrics_last(metric, cache_dir):
    """BGeometrics 免費層 15 次/日：當日快取，避免重複消耗額度。
    注意：快取只限當日抓取的原始回應，訊號新鮮度仍以數據本身日期判定。"""
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    path = os.path.join(cache_dir, f"bgeometrics_{metric}_{today}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    data = _get_json(f"https://api.bgeometrics.com/v1/{metric}/last", timeout=20)
    os.makedirs(cache_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    return data


def fetch_onchain_signals(signals, price, cache_dir):
    rows = _coinmetrics("CapMVRVCur,PriceUSD,SplyCur,FlowInExUSD,FlowOutExUSD,SplyExNtv", page_size=10)
    latest = rows[-1]
    cm_as_of = _parse_date(latest["time"])
    mvrv = float(latest["CapMVRVCur"])
    cm_price = float(latest["PriceUSD"])
    supply = float(latest["SplyCur"])

    def mvrv_sig(sig):
        sig.value = f"{mvrv:.3f}"
        sig.numeric = round(mvrv, 3)
        sig.as_of = cm_as_of
        sig.source = "CoinMetrics Community API（CapMVRVCur）"
        if mvrv < 0.8:
            sig.reading, sig.bias = "深度低估（<0.8，全市場平均虧損逾兩成）", 1.8
        elif mvrv < 1.0:
            sig.reading, sig.bias = "低估（<1，平均持幣成本高於現價，熊市/底部區特徵）", 1.2
        elif mvrv < 1.5:
            sig.reading, sig.bias = "中性偏低（1.0–1.5）", 0.3
        elif mvrv < 2.5:
            sig.reading, sig.bias = "偏熱（1.5–2.5）", -0.6
        elif mvrv < 3.5:
            sig.reading, sig.bias = "過熱（2.5–3.5）", -1.4
        else:
            sig.reading, sig.bias = "歷史頂部區（>3.5）", -2.0
    _signal(signals, "mvrv", "MVRV", "B_onchain", "onchain_daily", mvrv_sig)

    def nupl_sig(sig):
        nupl = 1 - 1 / mvrv
        sig.value = f"{nupl:.3f}"
        sig.numeric = round(nupl, 3)
        sig.as_of = cm_as_of
        sig.source = "自算 NUPL = 1 − 1/MVRV（CoinMetrics MVRV）"
        if nupl < 0:
            sig.reading, sig.bias = "投降區（<0，全市場淨未實現虧損）", 1.6
        elif nupl < 0.25:
            sig.reading, sig.bias = "希望/恐懼區（0–0.25）", 0.6
        elif nupl < 0.5:
            sig.reading, sig.bias = "樂觀區（0.25–0.5）", 0.0
        elif nupl < 0.75:
            sig.reading, sig.bias = "信念區（0.5–0.75）", -0.8
        else:
            sig.reading, sig.bias = "狂熱區（>0.75，歷史頂部）", -2.0
    _signal(signals, "nupl", "NUPL（淨未實現損益）", "B_onchain", "onchain_daily", nupl_sig)

    def realized_price_sig(sig):
        rp = cm_price / mvrv
        dev = (price / rp - 1) * 100
        sig.value = f"${rp:,.0f}（現價偏離 {dev:+.1f}%）"
        sig.numeric = round(rp)
        sig.as_of = cm_as_of
        sig.source = "自算（CoinMetrics 價格 / MVRV）"
        sig.reading = "全市場平均成本；現價在其下代表平均持有人虧損、歷史上是底部區條件之一"
        sig.bias = _clamp_bias(-dev / 15.0) if dev < 0 else _clamp_bias(-dev / 40.0)
    _signal(signals, "realized_price", "實現價格（平均成本）", "B_onchain", "onchain_daily", realized_price_sig)

    def mvrv_z_sig(sig):
        # MVRV Z = (市值 − 實現市值) / 歷史市值標準差；實現市值 = 市值 / MVRV
        hist = _coinmetrics("CapMrktCurUSD", page_size=10000, start="2010-01-01")
        caps = [float(r["CapMrktCurUSD"]) for r in hist if r.get("CapMrktCurUSD")]
        mcap = caps[-1]
        realized_cap = mcap / mvrv
        z = (mcap - realized_cap) / statistics.pstdev(caps)
        sig.value = f"{z:.2f}"
        sig.numeric = round(z, 2)
        sig.as_of = _parse_date(hist[-1]["time"])
        sig.source = "自算（CoinMetrics 市值歷史 + MVRV 推實現市值）"
        if z < 0:
            sig.reading, sig.bias = "綠色底部區（<0）", 1.6
        elif z < 1:
            sig.reading, sig.bias = "低估區（0–1）", 0.8
        elif z < 3:
            sig.reading, sig.bias = "中性（1–3）", 0.0
        elif z < 5:
            sig.reading, sig.bias = "偏熱（3–5）", -0.8
        elif z < 7:
            sig.reading, sig.bias = "過熱（5–7）", -1.5
        else:
            sig.reading, sig.bias = "歷史頂部紅區（>7）", -2.0
    _signal(signals, "mvrv_zscore", "MVRV Z-Score", "B_onchain", "onchain_daily", mvrv_z_sig)

    def puell_sig(sig):
        hist = _coinmetrics("IssTotUSD", page_size=400)
        issuance = [float(r["IssTotUSD"]) for r in hist if r.get("IssTotUSD")]
        if len(issuance) < 365:
            raise ValueError("IssTotUSD 樣本不足 365 天")
        puell = issuance[-1] / (sum(issuance[-365:]) / 365)
        sig.value = f"{puell:.2f}"
        sig.numeric = round(puell, 2)
        sig.as_of = _parse_date(hist[-1]["time"])
        sig.source = "自算（CoinMetrics IssTotUSD / 365 日均）"
        if puell < 0.5:
            sig.reading, sig.bias = "礦工收入極低（<0.5，歷史底部區）", 1.4
        elif puell < 1.0:
            sig.reading, sig.bias = "礦工收入偏低（0.5–1.0）", 0.6
        elif puell < 2.0:
            sig.reading, sig.bias = "正常（1.0–2.0）", 0.0
        elif puell < 4.0:
            sig.reading, sig.bias = "礦工獲利偏高（2.0–4.0）", -0.8
        else:
            sig.reading, sig.bias = "礦工暴利區（>4，歷史頂部）", -1.8
    _signal(signals, "puell", "Puell Multiple（礦工收入）", "B_onchain", "onchain_daily", puell_sig)

    def hash_ribbons_sig(sig):
        hist = _coinmetrics("HashRate", page_size=90)
        rates = [float(r["HashRate"]) for r in hist if r.get("HashRate")]
        ma30, ma60 = _sma(rates, 30), _sma(rates, 60)
        state = "30DMA > 60DMA（礦工投降結束/復甦）" if ma30 > ma60 else "30DMA < 60DMA（礦工承壓中）"
        sig.value = state
        sig.as_of = _parse_date(hist[-1]["time"])
        sig.source = "自算（CoinMetrics HashRate 30/60DMA）"
        sig.reading = "Hash Ribbons：投降期結束的交叉歷史上常出現在底部之後"
        sig.bias = 0.8 if ma30 > ma60 else -0.5
    _signal(signals, "hash_ribbons", "Hash Ribbons（算力帶）", "B_onchain", "onchain_daily", hash_ribbons_sig)

    # BGeometrics：SOPR 系列免費層延遲 7 天 -> 依新鮮度鐵則多半被排除，照實呈現
    for metric, key, name, field in [
        ("sopr", "sopr", "SOPR", "sopr"),
        ("sth-sopr", "sth_sopr", "短期持有者 SOPR", "sthSopr"),
        ("lth-sopr", "lth_sopr", "長期持有者 SOPR", "lthSopr"),
    ]:
        def sopr_sig(sig, metric=metric, field=field):
            data = _bgeometrics_last(metric, cache_dir)
            val = float(data[field])
            sig.value = f"{val:.3f}" + ("（免費層延遲數據）" if data.get("delayed") else "")
            sig.numeric = val
            sig.as_of = _parse_date(data["d"])
            sig.source = "BGeometrics API（免費層）"
            if val < 0.95:
                sig.reading, sig.bias = "虧損賣出主導（<0.95，投降特徵）", 1.0
            elif val < 1.0:
                sig.reading, sig.bias = "平均虧損賣出（0.95–1.0）", 0.4
            elif val < 1.05:
                sig.reading, sig.bias = "損益平衡附近（1.0–1.05）", 0.0
            else:
                sig.reading, sig.bias = "獲利了結主導（>1.05）", -0.6
        _signal(signals, key, name, "B_onchain", "onchain_daily", sopr_sig)

    def reserve_risk_sig(sig):
        data = _bgeometrics_last("reserve-risk", cache_dir)
        val = float(data["reserveRisk"])
        sig.value = f"{val:.5f}"
        sig.numeric = val
        sig.as_of = _parse_date(data["d"])
        sig.source = "BGeometrics API（免費層）"
        if val < 0.002:
            sig.reading, sig.bias = "極低（<0.002，長期持有者信心高、歷史底部區）", 1.4
        elif val < 0.005:
            sig.reading, sig.bias = "偏低（0.002–0.005）", 0.7
        elif val < 0.02:
            sig.reading, sig.bias = "中性（0.005–0.02）", 0.0
        else:
            sig.reading, sig.bias = "偏高（>0.02，持有者急於賣出、頂部風險）", -1.2
    _signal(signals, "reserve_risk", "Reserve Risk", "B_onchain", "onchain_daily", reserve_risk_sig)

    def supply_pl_sig(sig):
        profit = _bgeometrics_last("supply-profit", cache_dir)
        loss = _bgeometrics_last("supply-loss", cache_dir)
        p, l = float(profit["supplyProfitBtc"]), float(loss["supplyLossBtc"])
        loss_pct = l / (p + l) * 100
        sig.value = f"虧損供應 {l:,.0f} BTC（{loss_pct:.1f}%）/ 獲利供應 {p:,.0f} BTC"
        sig.numeric = round(loss_pct, 1)
        sig.as_of = _parse_date(loss["d"])
        sig.source = "BGeometrics API（免費層）"
        if loss_pct > 55:
            sig.reading, sig.bias = "過半供應虧損（歷史熊市末段/底部區條件）", 1.4
        elif loss_pct > 40:
            sig.reading, sig.bias = "虧損供應偏高（40–55%）", 0.7
        elif loss_pct > 20:
            sig.reading, sig.bias = "中性（20–40%）", 0.0
        else:
            sig.reading, sig.bias = "幾乎全市場獲利（<20% 虧損，頂部風險）", -1.2
    _signal(signals, "supply_in_loss", "供應虧損比例", "B_onchain", "onchain_daily", supply_pl_sig)

    def illiquid_sig(sig):
        data = _bgeometrics_last("illiquid-supply", cache_dir)
        illiq = float(data["illiquidSupply"])
        sig.value = f"非流動供應 {illiq:,.0f} BTC（佔供應 {illiq / supply * 100:.1f}%）"
        sig.numeric = round(illiq / supply * 100, 1)
        sig.as_of = _parse_date(data["d"])
        sig.source = "BGeometrics API（免費層）"
        sig.reading = "非流動供應占比高代表籌碼沉澱；需看變化方向，單點只作背景"
        sig.bias = None
    _signal(signals, "illiquid_supply", "非流動供應（LTH 籌碼代理）", "B_onchain", "onchain_daily", illiquid_sig)

    # 交易所儲備與淨流向（同時屬資金面，放 D 類計分）
    def ex_reserve_sig(sig):
        reserves = float(latest["SplyExNtv"])
        week_ago = float(rows[-8]["SplyExNtv"]) if len(rows) >= 8 else None
        change = f"，7 日變化 {reserves - week_ago:+,.0f} BTC" if week_ago else ""
        sig.value = f"{reserves:,.0f} BTC（佔供應 {reserves / supply * 100:.1f}%）{change}"
        sig.numeric = reserves
        sig.as_of = cm_as_of
        sig.source = "CoinMetrics Community API（SplyExNtv，flash 估計）"
        if week_ago:
            sig.reading = "交易所儲備下降＝提幣沉澱偏多；上升＝進場賣壓偏空"
            sig.bias = _clamp_bias(-(reserves - week_ago) / 20000.0)
            if abs(reserves - week_ago) > 150000:
                sig.reading += "；⚠ 單週變化異常大（flash 估計，可能為交易所錢包遷移），引用前須第二來源交叉確認，分數封頂"
                sig.bias = max(-0.5, min(0.5, sig.bias))
        else:
            sig.reading, sig.bias = "儲備水位背景值", None
    _signal(signals, "exchange_reserves", "交易所 BTC 儲備", "D_flows", "onchain_daily", ex_reserve_sig)

    def ex_flow_sig(sig):
        net7 = sum(float(r["FlowInExUSD"]) - float(r["FlowOutExUSD"]) for r in rows[-7:])
        sig.value = f"7 日淨流入 ${net7 / 1e9:+.2f}B（正=進交易所）"
        sig.numeric = round(net7 / 1e9, 2)
        sig.as_of = cm_as_of
        sig.source = "CoinMetrics Community API（FlowIn/OutExUSD，flash 估計）"
        sig.reading = "持續淨流入代表賣壓準備；淨流出代表提幣持有"
        sig.bias = _clamp_bias(-net7 / 2e9)
        if abs(net7) > 8e9:
            sig.reading += "；⚠ 金額異常大（flash 估計），引用前須第二來源交叉確認，分數封頂"
            sig.bias = max(-0.5, min(0.5, sig.bias))
    _signal(signals, "exchange_netflow", "交易所淨流向（7 日）", "D_flows", "onchain_daily", ex_flow_sig)


# ---------------------------------------------------------------- C 衍生品
def fetch_derivatives_signals(signals):
    def funding_sig(sig):
        data = _get_json("https://www.okx.com/api/v5/public/funding-rate?instId=BTC-USDT-SWAP")["data"][0]
        rate = float(data["fundingRate"]) * 100
        hist = _get_json("https://www.okx.com/api/v5/public/funding-rate-history?instId=BTC-USDT-SWAP&limit=21")["data"]
        avg7 = statistics.mean(float(h["realizedRate"]) for h in hist) * 100 if hist else rate
        sig.value = f"當期 {rate:+.4f}% / 近 7 日均 {avg7:+.4f}%（每 8 小時）"
        sig.numeric = round(avg7, 4)
        sig.as_of = datetime.now(timezone.utc)
        sig.source = "OKX 公開 API（BTC-USDT-SWAP）"
        if avg7 < -0.01:
            sig.reading, sig.bias = "空頭付費（負費率，做空擁擠、軋空燃料）", 0.9
        elif avg7 < 0.01:
            sig.reading, sig.bias = "中性（槓桿不擁擠）", 0.2
        elif avg7 < 0.05:
            sig.reading, sig.bias = "多頭付費偏高（槓桿偏熱）", -0.5
        else:
            sig.reading, sig.bias = "極端多頭擁擠（>0.05%，清算風險）", -1.4
    _signal(signals, "funding_rate", "資金費率（OKX 永續）", "C_derivatives", "intraday", funding_sig)

    def oi_sig(sig):
        hist = _get_json("https://www.okx.com/api/v5/rubik/stat/contracts/open-interest-volume?ccy=BTC&period=1D")["data"]
        # [ts, oi_usd, volume_usd]，新到舊
        oi_now = float(hist[0][1])
        oi_7d = float(hist[7][1]) if len(hist) > 7 else oi_now
        change = (oi_now / oi_7d - 1) * 100
        sig.value = f"OKX 合約 OI ${oi_now / 1e9:.2f}B（7 日 {change:+.1f}%）"
        sig.numeric = round(change, 1)
        sig.as_of = _ts(int(hist[0][0]) / 1000)
        sig.source = "OKX 公開 API（rubik OI）"
        sig.reading = "OI 快速膨脹＝槓桿堆積、波動放大；OI 出清後市場較乾淨"
        sig.bias = _clamp_bias(-change / 20.0)
    _signal(signals, "open_interest", "未平倉量變化（OKX）", "C_derivatives", "daily_market", oi_sig)

    def ls_sig(sig):
        hist = _get_json("https://www.okx.com/api/v5/rubik/stat/contracts/long-short-account-ratio?ccy=BTC&period=1D")["data"]
        ratio = float(hist[0][1])
        sig.value = f"{ratio:.2f}（多頭帳戶 / 空頭帳戶）"
        sig.numeric = ratio
        sig.as_of = _ts(int(hist[0][0]) / 1000)
        sig.source = "OKX 公開 API（rubik 多空比）"
        if ratio > 2.5:
            sig.reading, sig.bias = "散戶極端做多（反向指標偏空）", -0.9
        elif ratio > 1.8:
            sig.reading, sig.bias = "散戶偏多", -0.4
        elif ratio < 0.8:
            sig.reading, sig.bias = "散戶偏空（反向偏多）", 0.6
        else:
            sig.reading, sig.bias = "多空大致均衡", 0.0
    _signal(signals, "long_short_ratio", "多空帳戶比（OKX）", "C_derivatives", "daily_market", ls_sig)

    def liquidation_sig(sig):
        data = _get_json("https://www.okx.com/api/v5/public/liquidation-orders?instType=SWAP&uly=BTC-USDT&state=filled&limit=100")["data"]
        details = data[0]["details"] if data else []
        if not details:
            raise ValueError("OKX 近期清算資料為空")
        long_liq = sum(float(d["sz"]) for d in details if d.get("posSide") == "long")
        short_liq = sum(float(d["sz"]) for d in details if d.get("posSide") == "short")
        newest = max(int(d["time"]) for d in details)
        oldest = min(int(d["time"]) for d in details)
        sig.value = (f"最近 {len(details)} 筆（{(newest - oldest) / 3600000:.1f} 小時窗）："
                     f"多頭清算量 {long_liq:,.0f} / 空頭 {short_liq:,.0f}（張，僅 OKX 樣本）")
        sig.as_of = _ts(newest / 1000)
        sig.source = "OKX 公開 API（liquidation-orders，單所樣本非全市場）"
        sig.reading = "全市場清算總額需付費源（Coinglass）；此為單所方向樣本，不計分"
        sig.bias = None
    _signal(signals, "liquidations", "清算（OKX 樣本）", "C_derivatives", "intraday", liquidation_sig)

    def basis_sig(sig):
        mark = _get_json("https://www.okx.com/api/v5/public/mark-price?instType=SWAP&instId=BTC-USDT-SWAP")["data"][0]
        index = _get_json("https://www.okx.com/api/v5/market/index-tickers?instId=BTC-USDT")["data"][0]
        premium = (float(mark["markPx"]) / float(index["idxPx"]) - 1) * 100
        sig.value = f"永續標記價溢價 {premium:+.3f}%（mark ${float(mark['markPx']):,.0f} vs index ${float(index['idxPx']):,.0f}）"
        sig.numeric = round(premium, 3)
        sig.as_of = datetime.now(timezone.utc)
        sig.source = "OKX 公開 API（mark-price / index-tickers）"
        sig.reading = "溢價擴大＝槓桿追價；折價＝避險/做空壓力。季度期貨基差需另查（見登記冊）"
        sig.bias = _clamp_bias(-premium / 0.15)
    _signal(signals, "perp_premium", "永續合約溢價（基差代理）", "C_derivatives", "intraday", basis_sig)


# ---------------------------------------------------------------- D 資金面
def fetch_flow_signals(signals):
    def etf_sig(sig):
        html = _get("https://bitbo.io/treasuries/etf-flows/", timeout=25).decode("utf-8", "ignore")
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)
        parsed = []
        for row in rows[1:]:
            cells = [re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", c)).strip()
                     for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
            if len(cells) >= 2:
                try:
                    parsed.append((cells[0], float(cells[-1].replace(",", ""))))
                except ValueError:
                    continue
        if not parsed:
            raise ValueError("Bitbo ETF 表格解析失敗")
        latest_date = datetime.strptime(parsed[0][0], "%b %d, %Y").replace(tzinfo=timezone.utc)
        sum5 = sum(v for _, v in parsed[:5])
        sig.value = f"最新 {parsed[0][0]} ${parsed[0][1]:+,.1f}M；近 5 個交易日合計 ${sum5:+,.1f}M"
        sig.numeric = round(sum5, 1)
        sig.as_of = latest_date
        sig.source = "Bitbo（BitcoinTreasuries）ETF 流向表（Farside 403 時的替代源）"
        sig.reading = "ETF 是邊際買盤主源；持續淨流入支撐、持續流出壓制"
        sig.bias = _clamp_bias(sum5 / 800.0)
    _signal(signals, "etf_flows", "現貨 ETF 每日流向", "D_flows", "etf", etf_sig)

    def stablecoin_sig(sig):
        data = _get_json("https://stablecoins.llama.fi/stablecoins?includePrices=true", timeout=25)
        total = prev_week = prev_month = 0.0
        for asset in data.get("peggedAssets", []):
            if asset.get("pegType") != "peggedUSD":
                continue
            total += (asset.get("circulating") or {}).get("peggedUSD", 0)
            prev_week += (asset.get("circulatingPrevWeek") or {}).get("peggedUSD", 0)
            prev_month += (asset.get("circulatingPrevMonth") or {}).get("peggedUSD", 0)
        chg_w = (total / prev_week - 1) * 100 if prev_week else 0
        chg_m = (total / prev_month - 1) * 100 if prev_month else 0
        sig.value = f"美元穩定幣總量 ${total / 1e9:,.1f}B（7 日 {chg_w:+.2f}% / 30 日 {chg_m:+.2f}%）"
        sig.numeric = round(chg_m, 2)
        sig.as_of = datetime.now(timezone.utc)
        sig.source = "DefiLlama Stablecoins API"
        sig.reading = "穩定幣增發＝場外資金進場意願；萎縮＝資金撤離加密圈"
        sig.bias = _clamp_bias(chg_m / 2.0)
    _signal(signals, "stablecoin_supply", "穩定幣總供應增減", "D_flows", "stablecoin", stablecoin_sig)

    def stablecoin_chain_sig(sig):
        chains = _get_json("https://stablecoins.llama.fi/stablecoinchains", timeout=25)
        ranked = sorted(chains, key=lambda c: (c.get("totalCirculatingUSD") or {}).get("peggedUSD", 0), reverse=True)
        total = sum((c.get("totalCirculatingUSD") or {}).get("peggedUSD", 0) for c in ranked)
        top = "、".join(
            f"{c['name']} {(c.get('totalCirculatingUSD') or {}).get('peggedUSD', 0) / total * 100:.0f}%"
            for c in ranked[:4] if total)
        sig.value = f"鏈分布：{top}"
        sig.as_of = datetime.now(timezone.utc)
        sig.source = "DefiLlama Stablecoins API"
        sig.reading = "穩定幣在哪條鏈＝資金實際使用面（交易/DeFi/支付）；交易所儲備量需付費源，見登記冊缺口"
        sig.bias = None
    _signal(signals, "stablecoin_chains", "穩定幣鏈分布（使用面）", "D_flows", "stablecoin", stablecoin_chain_sig)


# ---------------------------------------------------------------- E 情緒
def fetch_sentiment_signals(signals):
    def fng_sig(sig):
        data = _get_json("https://api.alternative.me/fng/?limit=8")["data"]
        val = int(data[0]["value"])
        week_ago = int(data[7]["value"]) if len(data) > 7 else val
        sig.value = f"{val}（{data[0]['value_classification']}；7 日前 {week_ago}）"
        sig.numeric = val
        sig.as_of = _ts(int(data[0]["timestamp"]))
        sig.source = "alternative.me Fear & Greed API"
        if val <= 10:
            sig.reading, sig.bias = "極端恐懼（≤10，歷史上多為底部區而非賣點）", 1.4
        elif val <= 25:
            sig.reading, sig.bias = "恐懼（11–25）", 0.7
        elif val <= 55:
            sig.reading, sig.bias = "中性（26–55）", 0.0
        elif val <= 75:
            sig.reading, sig.bias = "貪婪（56–75）", -0.5
        else:
            sig.reading, sig.bias = "極端貪婪（>75，頂部風險）", -1.4
    _signal(signals, "fear_greed", "恐懼貪婪指數", "E_sentiment", "daily_market", fng_sig)


# ---------------------------------------------------------------- F 宏觀
def _yahoo_series(symbol, range_="3mo"):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range={range_}"
    result = _get_json(url)["chart"]["result"][0]
    closes = [c for c in result["indicators"]["quote"][0]["close"] if c is not None]
    meta = result["meta"]
    return closes, meta


def fetch_macro_signals(signals):
    specs = [
        ("nasdaq", "Nasdaq 指數", "%5EIXIC", "pct"),
        ("sp500", "S&P 500", "%5EGSPC", "pct"),
        ("us10y", "美債 10 年殖利率", "%5ETNX", "yield"),
        ("dxy", "美元指數 DXY", "DX-Y.NYB", "pct_inv"),
        ("gold", "黃金", "GC%3DF", "pct"),
        ("vix", "VIX 波動率", "%5EVIX", "vix"),
    ]
    for key, name, symbol, kind in specs:
        def macro_sig(sig, symbol=symbol, kind=kind):
            closes, meta = _yahoo_series(symbol)
            last = closes[-1]
            chg30 = (last / closes[-22] - 1) * 100 if len(closes) > 22 else 0
            sig.as_of = _ts(meta["regularMarketTime"])
            sig.source = "Yahoo Finance 公開圖表 API"
            if kind == "yield":
                sig.value = f"{last:.2f}%（近月 {chg30:+.1f}% 相對變化）"
                sig.numeric = round(last, 2)
                sig.reading = "殖利率上行壓制風險資產估值；下行鬆綁"
                sig.bias = _clamp_bias(-chg30 / 12.0)
            elif kind == "vix":
                sig.value = f"{last:.1f}"
                sig.numeric = round(last, 1)
                if last > 35:
                    sig.reading, sig.bias = "市場恐慌（>35，常伴隨風險資產投降）", 0.6
                elif last > 25:
                    sig.reading, sig.bias = "避險情緒高（25–35）", -0.4
                elif last < 15:
                    sig.reading, sig.bias = "市場自滿（<15）", -0.2
                else:
                    sig.reading, sig.bias = "正常（15–25）", 0.1
            elif kind == "pct_inv":
                sig.value = f"{last:.1f}（近月 {chg30:+.1f}%）"
                sig.numeric = round(last, 1)
                sig.reading = "美元走強通常壓制 BTC；走弱順風"
                sig.bias = _clamp_bias(-chg30 / 3.0)
            else:
                sig.value = f"{last:,.0f}（近月 {chg30:+.1f}%）" if last > 100 else f"{last:,.1f}（近月 {chg30:+.1f}%）"
                sig.numeric = round(chg30, 1)
                sig.reading = "與 BTC 風險偏好連動；美股轉弱時 BTC 難獨善其身" if key != "gold" else "避險與實質利率的溫度計，與 BTC 連動不穩定，只作背景"
                sig.bias = _clamp_bias(chg30 / 8.0) if key != "gold" else None
        _signal(signals, key, name, "F_macro", "macro_market", macro_sig)

    # FRED 免 key CSV：本機環境曾逾時，GitHub Actions 可能可達；讀不到就照實標未驗證
    fred_specs = [
        ("us2y", "美債 2 年殖利率（DGS2）", "DGS2", "macro_market", "yield"),
        ("m2", "M2 貨幣供給（月頻）", "M2SL", "macro_monthly", "level"),
        ("rrp", "逆回購餘額（週頻）", "RRPONTSYD", "macro_weekly", "level"),
        ("cpi", "CPI 通膨（月頻）", "CPIAUCSL", "macro_monthly", "level"),
        ("fedfunds", "聯邦基金利率", "FEDFUNDS", "macro_monthly", "yield"),
    ]
    for key, name, series, fresh_kind, kind in fred_specs:
        def fred_sig(sig, series=series, kind=kind):
            raw = _get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd=2025-01-01",
                       timeout=8).decode("utf-8", "replace")
            rows = [line.split(",") for line in raw.strip().splitlines()[1:] if "," in line]
            rows = [(r[0], float(r[1])) for r in rows if r[1] not in (".", "")]
            if not rows:
                raise ValueError("FRED 無有效列")
            date_text, val = rows[-1]
            sig.value = f"{val:,.2f}" + ("%" if kind == "yield" else "")
            sig.numeric = val
            sig.as_of = _parse_date(date_text)
            sig.source = f"FRED 公開 CSV（{series}，免 key）"
            sig.reading = "流動性/政策背景；方向判讀需配合趨勢，單點不計分"
            sig.bias = None
        _signal(signals, key, name, "F_macro", fresh_kind, fred_sig)


# ---------------------------------------------------------------- 交叉比對
def cross_check(signals):
    """回傳結論 dict：類別分數、一致/背離、信心、是否足以判斷。"""
    scored = [s for s in signals if s.fresh and s.bias is not None]
    fresh_all = [s for s in signals if s.fresh]
    categories = {}
    for cat in CATEGORIES:
        cat_signals = [s for s in scored if s.category == cat]
        if cat_signals:
            categories[cat] = {
                "name": CATEGORIES[cat],
                "score": round(statistics.mean(s.bias for s in cat_signals), 2),
                "signals": [s.key for s in cat_signals],
            }
    auto_categories = [c for c in categories if c != "G_celebrity"]
    fresh_ratio = len(fresh_all) / len(signals) if signals else 0
    enough = len(auto_categories) >= 4 and fresh_ratio >= 0.6

    overall = round(statistics.mean(c["score"] for c in categories.values()), 2) if categories else None
    pos = [c for c in categories.values() if c["score"] > 0.25]
    neg = [c for c in categories.values() if c["score"] < -0.25]
    neutral = [c for c in categories.values() if abs(c["score"]) <= 0.25]

    if not enough:
        verdict = "數據不足，不下方向判斷"
        confidence = "無（缺口過多）"
    elif len(pos) >= 3 and overall is not None and overall >= 0.4:
        verdict = "偏多（底部/修復條件累積）" if overall < 1.0 else "強烈偏多（多類訊號一致指向低估）"
        confidence = "高" if len(neg) == 0 and fresh_ratio >= 0.85 else "中"
    elif len(neg) >= 3 and overall is not None and overall <= -0.4:
        verdict = "偏空（風險/過熱條件累積）" if overall > -1.0 else "強烈偏空（多類訊號一致指向過熱/下行）"
        confidence = "高" if len(pos) == 0 and fresh_ratio >= 0.85 else "中"
    else:
        verdict = "分歧盤整（訊號互相矛盾，不追價不殺低）"
        confidence = "低（背離明顯）"

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_signals": len(signals),
        "fresh_signals": len(fresh_all),
        "fresh_ratio": round(fresh_ratio, 2),
        "scored_signals": len(scored),
        "categories": categories,
        "overall_score": overall,
        "agree_positive": [c["name"] for c in pos],
        "agree_negative": [c["name"] for c in neg],
        "neutral": [c["name"] for c in neutral],
        "enough_data": enough,
        "verdict": verdict,
        "confidence": confidence,
        "excluded": [f"{s.name}：{s.status}" + (f"（{s.error}）" if s.error else f"（數據 {s.as_of.date() if s.as_of else '?'}）")
                     for s in signals if not s.fresh],
    }


def render_markdown(signals, conclusion):
    lines = [
        f"# 老莫訊號表 {conclusion['generated_at'][:16].replace('T', ' ')} UTC",
        "",
        f"**結論：{conclusion['verdict']}**｜信心：{conclusion['confidence']}｜"
        f"整體分數 {conclusion['overall_score']}（-2 強空 .. +2 強多）｜"
        f"新鮮指標 {conclusion['fresh_signals']}/{conclusion['total_signals']}",
        "",
        f"- 同向偏多類別：{'、'.join(conclusion['agree_positive']) or '無'}",
        f"- 同向偏空類別：{'、'.join(conclusion['agree_negative']) or '無'}",
        f"- 中性類別：{'、'.join(conclusion['neutral']) or '無'}",
        "",
    ]
    for cat, cat_name in CATEGORIES.items():
        cat_signals = [s for s in signals if s.category == cat]
        if not cat_signals:
            continue
        score = conclusion["categories"].get(cat, {}).get("score", "—")
        lines.append(f"## {cat_name}（類別分數 {score}）")
        lines.append("")
        lines.append("| 指標 | 當下值 | 數據時間 (UTC) | 狀態 | 判讀 | 分數 | 來源 |")
        lines.append("|---|---|---|---|---|---|---|")
        for s in cat_signals:
            as_of = s.as_of.strftime("%Y-%m-%d %H:%M") if s.as_of else "—"
            value = s.value if s.value else f"讀不到（{s.error}）"
            bias = f"{s.bias:+.2f}" if (s.fresh and s.bias is not None) else "排除/不計分"
            lines.append(f"| {s.name} | {value} | {as_of} | {s.status} | {s.reading or '—'} | {bias} | {s.source or '—'} |")
        lines.append("")
    lines.append("## 排除清單（未驗證/過期，不進結論）")
    lines.append("")
    lines.extend(f"- {item}" for item in conclusion["excluded"]) if conclusion["excluded"] else lines.append("- 無")
    lines.append("")
    lines.append("> 鐵則：讀不到就明說並排除，禁止以舊數據或推估值代替。結論僅供老莫分析段落的方向與證據整理，非投資建議。")
    return "\n".join(lines)


def build_signal_table(cache_dir="cache"):
    signals = []
    price = fetch_price_signals(signals)
    fetch_onchain_signals(signals, price, cache_dir)
    fetch_derivatives_signals(signals)
    fetch_flow_signals(signals)
    fetch_sentiment_signals(signals)
    fetch_macro_signals(signals)
    conclusion = cross_check(signals)
    return signals, conclusion


def main(argv=None):
    parser = argparse.ArgumentParser(description="老莫全指標訊號表")
    parser.add_argument("--out", default="cache/laomo_signal_table.json")
    parser.add_argument("--md", default="cache/laomo_signal_table.md")
    parser.add_argument("--cache-dir", default="cache")
    args = parser.parse_args(argv)
    signals, conclusion = build_signal_table(args.cache_dir)
    payload = {"conclusion": conclusion, "signals": [s.to_dict() for s in signals]}
    for path, content in [(args.out, json.dumps(payload, ensure_ascii=False, indent=2)),
                          (args.md, render_markdown(signals, conclusion))]:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
    print(render_markdown(signals, conclusion))
    return 0


if __name__ == "__main__":
    sys.exit(main())
