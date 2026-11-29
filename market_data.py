import html
import os
import re
import json
import time
import calendar
import math
import statistics
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import quote
import feedparser

import presentation


# News collection and filtering are implemented in the data package.
from data.dca import (
    dca_usd_view,
    latest_close_on_or_before,
    load_dca_usd_snapshot,
    scheduled_dca_dates,
    update_dca_portfolio as _update_dca_portfolio_impl,
)

from data.prices import (
    parse_source_datetime,
    normalize_fng_response,
    fetch_fear_and_greed,
    validate_market_series,
    fetch_yahoo_market_series,
    fetch_market_series,
    validate_market_quote,
    fetch_yahoo_quote,
    fetch_coingecko_quotes,
    fetch_market_quote,
    validate_daily_history,
    fetch_yahoo_daily_history,
    fetch_daily_history,
    fetch_yahoo_daily_closes,
    _positive_price,
    _yahoo_nearest_btc_close,
    _binance_btc_daily_close,
    _coingecko_btc_history_close,
    fetch_historical_btc_close,
)

from data.onchain import (
    fetch_okx_ratio,
    fetch_bybit_account_ratio,
    fetch_trader_position_metrics,
    fetch_okx_spot_volume_metrics,
    fetch_blockchain_chart_metrics,
    fetch_onchain_activity_metrics,
    describe_long_short_ratio,
    format_trader_position_report,
    format_spot_volume_report,
    format_onchain_activity_report,
    format_chip_sentiment_report,
    fetch_stablecoin_market_cap_changes,
    format_market_structure_report,
    format_stablecoin_market_cap_report,
    format_oversold_report,
)

from data.indicators import (
    calc_rsi,
    calc_sma,
    calculate_market_structure,
    calculate_rsi_series,
    calculate_sma_series,
    find_rsi_oversold_events,
)

from data.news import (
    COINGECKO_IDS,
    YAHOO_SYMBOLS,
    vb,
    enrich_top_news_with_full_text,
    fetch_bytes,
    fetch_json,
    fetch_rss_news,
    is_core_crypto_news,
    is_pure_ai_news,
    published_datetime,
)










































def fetch_btc_mvrv(drawdown_pct=None):
    """以 CoinMetrics 歷史市值與實現市值計算真實 MVRV Z-Score，不以回撤代理值冒充。"""
    cache_path = os.path.join("cache", "mvrv_zscore_cache.json")
    coinmetrics_url = (
        "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
        "?assets=btc&metrics=CapMrktCurUSD,CapRealUSD&frequency=1d"
        "&start_time=2010-01-01&page_size=10000"
    )
    headers = {
        "User-Agent": "Mozilla/5.0 DailyCryptoPodcast/1.0",
        "Accept": "application/json",
    }

    def as_utc(value):
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)

    def pack(value, source, market_cap, realized_cap, stddev, as_of):
        number = float(value)
        if not math.isfinite(number) or number < -10 or number > 30:
            raise ValueError(f"CoinMetrics produced implausible MVRV Z-Score: {number}")
        zone = presentation.classify_mvrv_zscore(number)
        return {
            "value": round(number, 2),
            "mvrv_type": "z_score",
            "display_name": "MVRV Z-Score",
            "zone": zone,
            "source": source,
            "is_estimate": False,
            "market_cap": market_cap,
            "realized_cap": realized_cap,
            "market_cap_stddev": stddev,
            "as_of": as_of,
            "bar_pct": max(0, min(100, int((number + 1) / 8.0 * 100))),
            "report": (
                f"MVRV Z-Score {presentation.format_mvrv(number, 'z_score')}，"
                f"判讀為{zone}（{source}，截至 {as_of[:10]}；"
                "以歷史市值標準差計算）"
            ),
        }

    try:
        payload = fetch_json(
            coinmetrics_url, timeout=30, headers=headers, cache_bust_param=None
        )
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ValueError("CoinMetrics returned no historical BTC asset-metric rows.")

        valid_rows = []
        market_cap_rows = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                market_cap = float(row.get("CapMrktCurUSD"))
                observed = as_utc(row.get("time"))
            except (TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(market_cap) or market_cap <= 0:
                continue
            # 先保留完整市值序列，稍後截到最新有效 realized-cap 日期，避免分母使用未來資料。
            market_cap_rows.append((observed, market_cap))
            try:
                realized_cap = float(row.get("CapRealUSD"))
            except (TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(realized_cap) or realized_cap <= 0:
                continue
            valid_rows.append((observed, market_cap, realized_cap))

        if len(valid_rows) < 365:
            raise ValueError(
                f"CoinMetrics history too short for a defensible Z-Score: {len(valid_rows)} days."
            )
        valid_rows.sort(key=lambda item: item[0])
        observed, current_market_cap, current_realized_cap = valid_rows[-1]
        market_caps = [
            market_cap for market_date, market_cap in market_cap_rows
            if market_date <= observed
        ]
        age = datetime.now(timezone.utc) - observed
        if age < timedelta(minutes=-5) or age > timedelta(days=3):
            raise ValueError(f"CoinMetrics MVRV source is stale: {observed.isoformat()}")
        market_cap_stddev = statistics.pstdev(market_caps)
        if not math.isfinite(market_cap_stddev) or market_cap_stddev <= 0:
            raise ValueError("CoinMetrics market-cap standard deviation is invalid.")

        # 標準 MVRV Z-Score = (Market Cap - Realized Cap) / 歷史 Market Cap 標準差。
        z_score = (current_market_cap - current_realized_cap) / market_cap_stddev
        result = pack(
            z_score,
            "CoinMetrics historical CapMrktCurUSD / CapRealUSD",
            current_market_cap,
            current_realized_cap,
            market_cap_stddev,
            observed.isoformat(),
        )
        os.makedirs("cache", exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as cache_file:
            json.dump(result, cache_file, ensure_ascii=False, indent=2)
        print(
            f"[MVRV Z-Score] 即時計算完成：{result['value']:.2f}｜"
            f"有效歷史樣本 {len(valid_rows)} 天｜來源 CoinMetrics｜{observed.date()}"
        )
        return result
    except Exception as error:
        print(f"[MVRV Z-Score] CoinMetrics 即時計算失敗：{error}")

    # 備援來源：MacroMicro 公開的 Bitcoin MVRV Z-Score 序列頁（不需 API Key）。
    # 只讀取「Latest Stats」區塊中明確標示的最新日期與數值，不使用圖表刻度或其他指標。
    macromicro_url = "https://en.macromicro.me/series/8365/bitcoin-mvrv-zscore"
    try:
        raw = fetch_bytes(
            macromicro_url,
            timeout=25,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
            cache_bust_param=None,
        )
        page_html = raw.decode("utf-8", errors="replace")
        # 優先定位 Latest Stats，避免把圖表上的歷史極值或刻度誤認為最新值。
        latest_match = re.search(
            r"(?is)Latest\s+Stats(.*?)(?:Specs|Related\s+Charts|<footer|$)",
            page_html,
        )
        if not latest_match:
            raise ValueError("MacroMicro page has no readable Latest Stats section.")
        latest_text = html.unescape(
            re.sub(r"(?is)<[^>]+>", " ", latest_match.group(1))
        )
        latest_text = re.sub(r"\s+", " ", latest_text).strip()
        date_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", latest_text)
        if not date_match:
            raise ValueError("MacroMicro Latest Stats has no observation date.")
        date_text = date_match.group(1)
        date_value = datetime.strptime(date_text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        after_date = latest_text[date_match.end():]
        number_match = re.search(
            r"(?<![A-Za-z0-9])(-?\d+(?:,\d{3})*(?:\.\d+)?)(?![A-Za-z0-9])",
            after_date,
        )
        if not number_match:
            raise ValueError("MacroMicro Latest Stats has no numeric Z-Score.")
        macro_value = float(number_match.group(1).replace(",", ""))
        age = datetime.now(timezone.utc) - date_value
        if age < timedelta(minutes=-5) or age > timedelta(days=3):
            raise ValueError(f"MacroMicro MVRV Z-Score is stale: {date_text}")
        if not math.isfinite(macro_value) or macro_value < -10 or macro_value > 30:
            raise ValueError(f"MacroMicro returned an implausible Z-Score: {macro_value}")
        macro_zone = presentation.classify_mvrv_zscore(macro_value)
        macro_result = {
            "value": round(macro_value, 2),
            "mvrv_type": "z_score",
            "display_name": "MVRV Z-Score",
            "zone": macro_zone,
            "source": "MacroMicro public series (8365)",
            "is_estimate": False,
            "as_of": date_value.isoformat(),
            "bar_pct": max(0, min(100, int((macro_value + 1) / 8.0 * 100))),
            "report": (
                f"MVRV Z-Score {presentation.format_mvrv(macro_value, 'z_score')}，"
                f"判讀為{macro_zone}（MacroMicro，截至 {date_text}）"
            ),
        }
        os.makedirs("cache", exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as cache_file:
            json.dump(macro_result, cache_file, ensure_ascii=False, indent=2)
        print(
            f"[MVRV Z-Score] MacroMicro 公開序列備援成功："
            f"{macro_result['value']:.2f}｜{date_text}"
        )
        return macro_result
    except Exception as error:
        print(f"[MVRV Z-Score] MacroMicro 公開序列備援不可用：{error}")

    # 僅允許沿用 48 小時內、且明確標記為 Z-Score 的快取；舊 MVRV Ratio 不可冒充。
    try:
        if os.path.exists(cache_path):
            with open(cache_path, encoding="utf-8") as cache_file:
                cached = json.load(cache_file)
            cached_time = as_utc(cached.get("as_of"))
            cache_age = datetime.now(timezone.utc) - cached_time
            if (
                cached.get("mvrv_type") == "z_score"
                and cached.get("value") is not None
                and timedelta(0) <= cache_age <= timedelta(hours=48)
            ):
                cached_source = str(cached.get("source") or "MVRV Z-Score provider")
                cached["source"] = f"{cached_source} (48h cache)"
                cached["display_name"] = "MVRV Z-Score"
                cached["is_estimate"] = False
                cached["zone"] = presentation.classify_mvrv_zscore(cached["value"])
                cached["report"] = (
                    f"MVRV Z-Score {presentation.format_mvrv(cached['value'], 'z_score')}，"
                    f"判讀為{cached['zone']}（沿用 48 小時內 {cached_source} 快取）"
                )
                print(f"[MVRV Z-Score] 即時來源暫不可用，沿用有效快取 {cached['as_of']}")
                return cached
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"[MVRV Z-Score] 快取不可用：{error}")

    print("[MVRV Z-Score] 即時來源與有效快取皆不可用；本集略過此指標，繼續製片。")
    return None


def fetch_mvrv(drawdown_pct=None):
    return fetch_btc_mvrv(drawdown_pct)


def update_dca_portfolio(current_btc_usd, now_tw):
    return _update_dca_portfolio_impl(
        current_btc_usd,
        now_tw,
        fetch_yahoo_daily_closes=fetch_yahoo_daily_closes,
        fetch_historical_btc_close=fetch_historical_btc_close,
    )


def fetch_dca_data(current_btc_usd, now_tw):
    portfolio = update_dca_portfolio(current_btc_usd, now_tw)
    latest_record = portfolio["records"][-1]
    latest_month = latest_record["date"][:7]
    latest_month_data = portfolio["monthly_summary"].get(
        latest_month, {"twd_invested": 0, "btc_bought": "0.00000000"}
    )
    usd_view = dca_usd_view(portfolio, current_btc_usd)
    if not usd_view:
        raise RuntimeError("Unable to build a USD view from the latest DCA records.")
    dca_report = (
        "【BTC 長期定投（DCA）節目模擬帳本，金額一律為美元】\n"
        "比特汪在節目設定中自2025年10月起，每月25日模擬投入一筆固定部位；"
        "歷史檔以當期匯率換算成美元後播報，此帳本不是實際成交紀錄。\n"
        f"最近一次買進（{latest_record['date']}）："
        f"BTC {presentation.format_metric(latest_record['btc_price_usd'], 'price')}；"
        f"該期美元投入 {presentation.format_metric(usd_view['monthly_usd'], 'price')}，"
        f"買入 {latest_month_data['btc_bought']} BTC。\n"
        f"累計投入：{presentation.format_metric(usd_view['total_invested'], 'price')}；"
        f"累計持有：{usd_view['total_btc']} BTC。\n"
        f"平均成本：{presentation.format_metric(usd_view['avg_buy_price_usd'], 'price')} 每 BTC。\n"
        f"目前總價值：{presentation.format_metric(usd_view['current_value'], 'price')}；"
        f"帳面賺賠：{presentation.format_metric(usd_view['current_value'] - usd_view['total_invested'], 'price')} "
        f"（{presentation.format_metric(usd_view['roi_pct'], 'percent')}）。"
    )
    recent_records = portfolio["records"][-3:]
    lowest_record = min(
        portfolio["records"], key=lambda record: float(record["btc_price_usd"])
    )
    highest_record = max(
        portfolio["records"], key=lambda record: float(record["btc_price_usd"])
    )
    dca_slide_body = "\n".join(
        [
            f"累計投入 {presentation.format_metric(usd_view['total_invested'], 'price')}｜累計 {usd_view['total_btc']} BTC",
            f"平均成本 {presentation.format_metric(usd_view['avg_buy_price_usd'], 'price')}",
            (
                f"總市值 {presentation.format_metric(usd_view['current_value'], 'price')}｜"
                f"損益 {presentation.format_metric(usd_view['roi_pct'], 'percent')}"
            ),
            "近三次買進：" + "；".join(
                f"{record['date']} {presentation.format_metric(record['btc_price_usd'], 'price')}"
                for record in recent_records
            ),
            (
                f"歷史低／高：{presentation.format_metric(lowest_record['btc_price_usd'], 'price')}"
                f"（{lowest_record['date']}）／"
                f"{presentation.format_metric(highest_record['btc_price_usd'], 'price')}"
                f"（{highest_record['date']}）"
            ),
        ]
    )
    return {
        "portfolio": portfolio,
        "dca_report": dca_report,
        "dca_slide_body": dca_slide_body,
        "recent_records": recent_records,
        "lowest_record": lowest_record,
        "highest_record": highest_record,
        "usd_view": usd_view,
    }


CUSTOM_SOURCES_PATH = os.path.join("knowledge_base", "custom_sources.json")


def _html_to_text(raw):
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw or "")
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _load_enabled_custom_sources():
    try:
        with open(CUSTOM_SOURCES_PATH, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"custom_sources.json 未讀入，外部參考留空：{error}")
        return []
    items = payload if isinstance(payload, list) else []
    if isinstance(payload, dict):
        items = payload.get("sources") or []
    enabled = []
    for item in items:
        if not isinstance(item, dict) or item.get("enabled") is not True:
            continue
        if not str(item.get("url") or "").strip():
            continue
        enabled.append(item)
    enabled.sort(key=lambda item: int(item.get("priority") or 100))
    return enabled


def _custom_rss_items(source, tw_tz, now_utc):
    url = str(source["url"])
    feed = feedparser.parse(fetch_bytes(url, timeout=20, cache_bust_param=None))
    cutoff = now_utc - timedelta(hours=48)
    found = []
    for entry in feed.entries:
        published_at = published_datetime(entry, tw_tz)
        if published_at is None:
            continue
        published_utc = published_at.astimezone(timezone.utc)
        if published_utc > now_utc or published_utc < cutoff:
            continue
        if is_pure_ai_news(entry) or not is_core_crypto_news(entry):
            continue
        title = _html_to_text(str(entry.get("title") or ""))
        summary = _html_to_text(
            str(entry.get("summary") or entry.get("description") or "")
        )
        name = str(source.get("name") or "")
        if name:
            title = re.sub(re.escape(name), "", title, flags=re.I).strip()
            summary = re.sub(re.escape(name), "", summary, flags=re.I).strip()
        excerpt = summary[:2500].strip()
        if len(title) < 4 and len(excerpt) < 40:
            continue
        found.append({
            "title": title[:120],
            "excerpt": excerpt or title,
        })
        if len(found) >= 3:
            break
    return found


def _custom_webpage(source):
    raw = fetch_bytes(str(source["url"]), timeout=20, cache_bust_param=None)
    text = _html_to_text(raw.decode("utf-8", errors="ignore"))
    name = str(source.get("name") or "")
    if name:
        text = re.sub(re.escape(name), "", text, flags=re.I).strip()
    excerpt = text[:2500].strip()
    if len(excerpt) < 80:
        return None
    if len(excerpt) > 2500:
        excerpt = excerpt[:2500]
    title = str(source.get("note") or "研究頁正文").strip()
    title = re.sub(re.escape(name), "", title, flags=re.I).strip() if name else title
    return {"title": title[:80] or "研究頁正文", "excerpt": excerpt}


def fetch_custom_sources(tw_tz=None):
    """讀取 enabled 的自訂 RSS 與網頁，整理成不含站名的背景參考。失敗的來源直接跳過。"""
    if tw_tz is None:
        tw_tz = ZoneInfo("Asia/Taipei")
    now_utc = datetime.now(timezone.utc)
    references = []
    for source in _load_enabled_custom_sources():
        kind = str(source.get("type") or "").strip().lower()
        source_id = source.get("id") or source.get("url")
        try:
            if kind == "rss":
                references.extend(_custom_rss_items(source, tw_tz, now_utc))
            elif kind == "webpage":
                page = _custom_webpage(source)
                if page:
                    references.append(page)
            else:
                print(f"custom source {source_id} 類型不支援，已跳過。")
        except urllib.error.HTTPError as error:
            if error.code in (403, 429):
                continue
            print(f"custom source {source_id} 已跳過：{error}")
        except Exception as error:
            message = str(error)
            if "HTTP Error 403" in message or "HTTP Error 429" in message:
                continue
            print(f"custom source {source_id} 已跳過：{error}")
    print(f"custom sources：啟用來源整理出 {len(references)} 則背景參考。")
    return references[:8]


# ── 主流程：彙總所有市場數據 ──────────────────────────────────────────

def fetch_all_market_data(now_tw, is_test):
    tw_tz = now_tw.tzinfo
    today_str = now_tw.strftime("%Y年%m月%d日")
    data_fetched_at = now_tw.strftime("%Y-%m-%d %H:%M 台灣時間")

    # 1. 抓取 RSS 新聞並提取焦點新聞完整全文
    entries = fetch_rss_news(tw_tz)
    entries = enrich_top_news_with_full_text(entries, max_articles=4)

    # 2. 恐慌貪婪指數
    today_fng, yest_fng = fetch_fear_and_greed()
    fng_num = int(today_fng["value"]) if today_fng else None

    # 3. 各大幣行情與技術指標
    syms = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "ADAUSDT", "ZECUSDT"]
    cdata = {}
    spot_prices = {}
    daily_histories = {}
    try:
        primary_quotes = fetch_coingecko_quotes()
    except Exception as error:
        print(f"CoinGecko batch quotes unavailable; each coin will use the backup API: {error}")
        primary_quotes = {}

    for s in syms:
        name = s.replace("USDT", "")
        if s in ("BTCUSDT", "ETHUSDT"):
            daily_histories[name] = fetch_daily_history(s)
            cl = [row["close"] for row in daily_histories[name]]
            rsi_series = calculate_rsi_series(cl)
            rsi = f"{rsi_series[-1]:.2f}" if rsi_series[-1] is not None else ""
        else:
            lim = 210 if s in ["SOLUSDT", "XRPUSDT"] else 5
            cl = fetch_market_series(s, "1d", lim)
            rsi = calc_rsi(cl, 14) if lim == 210 else ""
        spot_prices[name], pct = fetch_market_quote(s, primary_quotes)
        cdata[name] = (cl, pct, rsi)

    btc_w = fetch_market_series("BTCUSDT", "1w", 210)
    btc_cl, btc_pct, btc_rsi = cdata["BTC"]
    eth_cl, eth_pct, eth_rsi = cdata["ETH"]
    cur_p = str(presentation.round_usd(spot_prices["BTC"]))

    btc_metrics = calculate_market_structure(
        daily_histories["BTC"], spot_prices["BTC"], now_tw.date()
    )
    eth_metrics = calculate_market_structure(
        daily_histories["ETH"], spot_prices["ETH"], now_tw.date()
    )
    btc_oversold_events = find_rsi_oversold_events(
        daily_histories["BTC"], btc_metrics["rsi_series"], now_tw.date()
    )
    ma100d = str(presentation.round_usd(btc_metrics["sma_100"]))
    ma200d = str(presentation.round_usd(btc_metrics["sma_200"]))
    ma100w, ma200w = calc_sma(btc_w, 100), calc_sma(btc_w, 200)
    eth_ma100d = str(presentation.round_usd(eth_metrics["sma_100"]))
    eth_ma200d = str(presentation.round_usd(eth_metrics["sma_200"]))

    btc_technical_report = format_market_structure_report(
        "BTC", btc_metrics, spot_prices["BTC"]
    )
    eth_technical_report = format_market_structure_report(
        "ETH", eth_metrics, spot_prices["ETH"]
    )
    btc_oversold_report = format_oversold_report(
        btc_oversold_events, btc_metrics["rsi_series"]
    )

    # 4. 籌碼與鏈上數據
    stablecoin_changes = fetch_stablecoin_market_cap_changes()
    stablecoin_report = format_stablecoin_market_cap_report(stablecoin_changes)
    trader_position_metrics = fetch_trader_position_metrics()
    okx_spot_volume_metrics = fetch_okx_spot_volume_metrics()
    onchain_activity_metrics = fetch_onchain_activity_metrics()
    trader_position_report = format_trader_position_report(trader_position_metrics)
    spot_volume_report = format_spot_volume_report(okx_spot_volume_metrics)
    onchain_activity_report = format_onchain_activity_report(onchain_activity_metrics)
    chip_sentiment_report = format_chip_sentiment_report(
        fng_num,
        btc_metrics,
        okx_spot_volume_metrics,
    )

    mvrv = fetch_btc_mvrv()
    if mvrv:
        # Z-Score 必須沿用自身的標準差區間，不得再被恐慌指數／均線覆寫判讀。
        mvrv_zone = mvrv["zone"]
        mvrv["report"] = (
            f"MVRV Z-Score {presentation.format_mvrv(mvrv['value'], 'z_score')}，"
            f"判讀為{mvrv_zone}（{mvrv['source']}）"
        )
    else:
        mvrv = {}
    dca_snapshot = load_dca_usd_snapshot(spot_prices["BTC"])
    custom_references = fetch_custom_sources(tw_tz)

    coins_lines = []
    for name, (cl, pct, rsi) in cdata.items():
        sgn = "+" if pct >= 0 else ""
        r_txt = f" | RSI {rsi}" if rsi else ""
        coins_lines.append(
            f"{name}: {presentation.format_coin_price(name, spot_prices[name])} ({sgn}{pct:.2f}%{r_txt})"
        )
    coins_summary = "\n".join(coins_lines)

    fear_report = (
        f"今日 {today_fng['value']} ({today_fng['value_classification']})"
        + (
            f" / 昨日 {yest_fng['value']} ({yest_fng['value_classification']})"
            if yest_fng else ""
        )
        if today_fng else ""
    )

    s1 = (
        f"BTC 即時價格：{presentation.format_usd(cur_p)} USD\n"
        f"日線均線：100日 {presentation.format_usd(ma100d)} / 200日 {presentation.format_usd(ma200d)}\n"
        f"週線均線：100週 {presentation.format_usd(ma100w)} / 200週 {presentation.format_usd(ma200w)}\n"
        f"14日 RSI：{btc_rsi}"
    )
    eth_slide = (
        f"ETH 即時價格：{presentation.format_usd(spot_prices['ETH'])} USD ({eth_pct:+.2f}% 24H)\n"
        f"日線均線：100日 {presentation.format_usd(eth_ma100d)} / 200日 {presentation.format_usd(eth_ma200d)}\n"
        f"14日 RSI：{eth_rsi}"
    )

    return {
        "entries": entries,
        "today_fng": today_fng,
        "yest_fng": yest_fng,
        "fng_num": fng_num,
        "cdata": cdata,
        "spot_prices": spot_prices,
        "daily_histories": daily_histories,
        "cur_p": cur_p,
        "btc_pct": btc_pct,
        "btc_rsi": btc_rsi,
        "eth_pct": eth_pct,
        "eth_rsi": eth_rsi,
        "ma100d": ma100d,
        "ma200d": ma200d,
        "ma100w": ma100w,
        "ma200w": ma200w,
        "eth_ma100d": eth_ma100d,
        "eth_ma200d": eth_ma200d,
        "btc_metrics": btc_metrics,
        "eth_metrics": eth_metrics,
        "btc_oversold_events": btc_oversold_events,
        "stablecoin_changes": stablecoin_changes,
        "stablecoin_report": stablecoin_report,
        "trader_position_metrics": trader_position_metrics,
        "okx_spot_volume_metrics": okx_spot_volume_metrics,
        "onchain_activity_metrics": onchain_activity_metrics,
        "trader_position_report": trader_position_report,
        "spot_volume_report": spot_volume_report,
        "onchain_activity_report": onchain_activity_report,
        "chip_sentiment_report": chip_sentiment_report,
        "btc_technical_report": btc_technical_report,
        "eth_technical_report": eth_technical_report,
        "btc_oversold_report": btc_oversold_report,
        "coins_summary": coins_summary,
        "fear_report": fear_report,
        "data_fetched_at": data_fetched_at,
        "s1": s1 + (f"\n{mvrv['report']}" if mvrv.get("report") else ""),
        "eth_slide": eth_slide,
        "mvrv": mvrv,
        "dca_snapshot": dca_snapshot,
        "custom_references": custom_references,
    }
