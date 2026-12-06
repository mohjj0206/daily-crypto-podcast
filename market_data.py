"""Backward-compatible facade for market data, DCA, and research metrics.

New code should import from the focused modules under data/. Existing pipeline
entry points can continue importing from market_data during migration.
"""

import presentation

from data.custom_sources import fetch_custom_sources
from scripts.production_rules import daily_rules
from data.dca import (
    dca_usd_view,
    latest_close_on_or_before,
    load_dca_usd_snapshot,
    scheduled_dca_dates,
    update_dca_portfolio as _update_dca_portfolio_impl,
)
from data.indicators import (
    calc_rsi,
    calc_sma,
    calculate_market_structure,
    calculate_rsi_series,
    calculate_sma_series,
    find_rsi_oversold_events,
)
from data.mvrv import fetch_btc_mvrv, fetch_mvrv
from data.news import (
    COINGECKO_IDS,
    YAHOO_SYMBOLS,
    vb,
    enrich_top_news_with_full_text,
    prioritize_content_rich_news,
    fetch_bytes,
    fetch_json,
    fetch_rss_news,
    rss_content_length,
    is_core_crypto_news,
    is_pure_ai_news,
    published_datetime,
)
from data.onchain import (
    describe_long_short_ratio,
    fetch_blockchain_chart_metrics,
    fetch_bybit_account_ratio,
    fetch_okx_ratio,
    fetch_okx_spot_volume_metrics,
    fetch_onchain_activity_metrics,
    fetch_stablecoin_market_cap_changes,
    fetch_trader_position_metrics,
    format_chip_sentiment_report,
    format_market_structure_report,
    format_onchain_activity_report,
    format_oversold_report,
    format_spot_volume_report,
    format_stablecoin_market_cap_report,
    format_trader_position_report,
)
from data.prices import (
    _binance_btc_daily_close,
    _coingecko_btc_history_close,
    _positive_price,
    _yahoo_nearest_btc_close,
    fetch_coingecko_quotes,
    fetch_daily_history,
    fetch_fear_and_greed,
    fetch_historical_btc_close,
    fetch_market_quote,
    fetch_market_series,
    fetch_yahoo_daily_closes,
    fetch_yahoo_daily_history,
    fetch_yahoo_market_series,
    fetch_yahoo_quote,
    normalize_fng_response,
    parse_source_datetime,
    validate_daily_history,
    validate_market_quote,
    validate_market_series,
)


def update_dca_portfolio(current_btc_usd, now_tw):
    return _update_dca_portfolio_impl(
        current_btc_usd,
        now_tw,
        fetch_yahoo_daily_closes=fetch_yahoo_daily_closes,
        fetch_historical_btc_close=fetch_historical_btc_close,
    )


def fetch_optional_dca_data(current_btc_usd, now_tw):
    """Return the optional DCA segment, without failing the daily episode.

    DCA is a supplementary segment. A missing historical FX quote, a Yahoo
    Finance outage, or a malformed legacy ledger must not abort the core
    market-news production pipeline. The failure is logged and the caller
    omits the DCA slide for this episode; the ledger itself is not reset here.
    """
    try:
        data = fetch_dca_data(current_btc_usd, now_tw)
        if not isinstance(data, dict) or not data.get("portfolio") or not data.get("usd_view"):
            raise RuntimeError("DCA provider returned an incomplete snapshot.")
        return data
    except Exception as error:
        print(
            "[DCA] Optional DCA segment unavailable; "
            f"omitting this episode's DCA slide without stopping production: {error}"
        )
        return {}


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


def fetch_all_market_data(now_tw, is_test):
    tw_tz = now_tw.tzinfo
    today_str = now_tw.strftime("%Y年%m月%d日")
    data_fetched_at = now_tw.strftime("%Y-%m-%d %H:%M 台灣時間")

    # 1. 抓取 RSS 新聞並提取焦點新聞完整全文
    rules = daily_rules()
    candidate_limit = rules["rss_candidate_limit"]
    body_min_chars = rules["rss_min_body_chars"]
    leading_count = rules["rss_leading_selection_count"]
    min_substantive = rules["rss_min_substantive_articles"]
    entries = fetch_rss_news(tw_tz)
    # 先擴充可調整數量的候選新聞，再依可調整的正文長度及前段篇數檢查深度。
    entries = enrich_top_news_with_full_text(entries, max_articles=candidate_limit, max_workers=5)
    entries = prioritize_content_rich_news(entries, min_chars=body_min_chars)
    substantive_pool = sum(1 for _, entry in entries if rss_content_length(entry) >= body_min_chars)
    substantive_articles = sum(
        1 for _, entry in entries[:leading_count]
        if rss_content_length(entry) >= body_min_chars
    )
    print(
        f"[RSS Content Gate] candidate pool: {substantive_pool}/{min(len(entries), candidate_limit)} substantive; "
        f"leading selection: {substantive_articles}/{leading_count}; required >= {min_substantive}."
    )
    if substantive_articles < min_substantive:
        raise RuntimeError(
            f"RSS 內容深度門檻未通過：已檢查最多 {candidate_limit} 則即時候選新聞，"
            f"只有 {substantive_pool} 則具有至少 {body_min_chars} 字的原始摘要、RSS 內文或可擷取正文；"
            f"前 {leading_count} 則至少需要 {min_substantive} 則，已停止製片與上傳，不以標題拼湊報導。"
        )

    # 研究 RSS 也是本節目深度來源；回溯窗口與最低篇數可由本次製片規則調整。
    custom_references = fetch_custom_sources(tw_tz)
    research_rss_items = [
        item for item in custom_references
        if isinstance(item, dict) and item.get("source_type") == "rss"
    ]
    research_publishers = {
        str(item.get("source_name") or "")
        for item in research_rss_items
        if item.get("source_name")
    }
    min_research_items = rules["rss_min_research_items"]
    if len(research_rss_items) < min_research_items:
        raise RuntimeError(
            f"RSS 研究資料品質門檻未通過：近 {rules['rss_research_window_days']} 日只有 "
            f"{len(research_rss_items)} 篇可用研究 RSS，至少需要 {min_research_items} 篇；"
            "已停止製片與上傳，不以一般行情資料冒充深度研究。"
        )
    print(
        f"[RSS Research Gate] PASSED: {len(research_rss_items)} current research references "
        f"from {len(research_publishers)} research publishers ({rules['rss_research_window_days']}-day window)."
    )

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

    coins_lines = []
    for name, (cl, pct, rsi) in cdata.items():
        sgn = "+" if pct >= 0 else ""
        r_txt = f" | RSI {rsi}" if rsi else ""
        coins_lines.append(
            f"{name}: {presentation.format_coin_price(name, spot_prices[name])} ({sgn}{pct:.2f}%{r_txt})"
        )
    coins_summary = "\n".join(coins_lines)

    fear_report = (
        f"最新公布 {today_fng['data_date_utc']} UTC："
        f"{today_fng['value']} ({today_fng['value_classification']})｜"
        f"來源 {today_fng.get('source', '未知')}｜"
        f"觀測時間 {today_fng.get('observed_at_utc', '')}"
        + (
            f" / 前次 {yest_fng['value']} ({yest_fng['value_classification']})"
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
