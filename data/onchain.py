"""On-chain, derivatives, stablecoin, and market-structure metrics."""

import math
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import presentation
from data.news import fetch_json


def fetch_okx_ratio(endpoint, params, label):
    try:
        query = "&".join(f"{key}={quote(str(value), safe='')}" for key, value in params.items())
        response = fetch_json(
            f"https://www.okx.com/api/v5/rubik/stat/contracts/{endpoint}?{query}",
            timeout=10,
        )
        if not isinstance(response, dict) or response.get("code") != "0":
            raise ValueError(f"OKX returned an unsuccessful {label} response.")
        records = response.get("data")
        if not isinstance(records, list) or not records:
            raise ValueError(f"OKX returned no {label} records.")
        valid_records = []
        for record in records:
            try:
                values = record.get("value") if isinstance(record, dict) else record
                timestamp_ms, ratio = values
                timestamp = datetime.fromtimestamp(
                    float(timestamp_ms) / 1000, timezone.utc
                )
                ratio = float(ratio)
                age = datetime.now(timezone.utc) - timestamp
                if (
                    not math.isfinite(ratio)
                    or ratio <= 0
                    or age < timedelta(minutes=-5)
                    or age > timedelta(hours=36)
                ):
                    continue
                valid_records.append((timestamp, ratio))
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                continue
        if not valid_records:
            raise ValueError(f"OKX returned no fresh valid {label} records.")
        timestamp, ratio = max(valid_records, key=lambda record: record[0])
        return {"source": "OKX", "label": label, "timestamp": timestamp, "ratio": ratio}
    except Exception as error:
        print(f"OKX {label} unavailable; omitting this ratio: {error}")
        return None


def fetch_bybit_account_ratio():
    try:
        response = fetch_json(
            "https://api.bybit.com/v5/market/account-ratio"
            "?category=linear&symbol=BTCUSDT&period=1d&limit=1",
            timeout=10,
        )
        if not isinstance(response, dict) or response.get("retCode") != 0:
            raise ValueError("Bybit returned an unsuccessful account-ratio response.")
        records = response.get("result", {}).get("list", [])
        if not records:
            raise ValueError("Bybit returned no account-ratio records.")
        record = records[0]
        timestamp = datetime.fromtimestamp(
            float(record["timestamp"]) / 1000, timezone.utc
        )
        buy_ratio = float(record["buyRatio"])
        sell_ratio = float(record["sellRatio"])
        age = datetime.now(timezone.utc) - timestamp
        if (
            not math.isfinite(buy_ratio)
            or not math.isfinite(sell_ratio)
            or buy_ratio <= 0
            or sell_ratio <= 0
            or age < timedelta(minutes=-5)
            or age > timedelta(hours=36)
        ):
            raise ValueError("Bybit account-ratio data is invalid or stale.")
        return {
            "source": "Bybit",
            "label": "全體帳戶多空比",
            "timestamp": timestamp,
            "ratio": buy_ratio / sell_ratio,
        }
    except Exception as error:
        print(f"Bybit account ratio unavailable; omitting it: {error}")
        return None


def fetch_trader_position_metrics():
    # 持倉代理屬於加值分析；任一交易所端點失效，不應中止整集製片。
    def safe_ratio(label, fetcher):
        try:
            return fetcher()
        except Exception as error:
            print(f"{label} unavailable; omitting this sub-metric: {error}")
            return None

    all_accounts = safe_ratio(
        "OKX 全體帳戶多空比",
        lambda: fetch_okx_ratio(
            "long-short-account-ratio",
            {"ccy": "BTC", "period": "1D"},
            "全體帳戶多空人數比",
        ),
    )
    top_accounts = safe_ratio(
        "OKX 前列交易者帳戶多空比",
        lambda: fetch_okx_ratio(
            "long-short-account-ratio-contract-top-trader",
            {"instId": "BTC-USDT-SWAP", "period": "1D"},
            "前列交易者帳戶多空比",
        ),
    )
    top_positions = safe_ratio(
        "OKX 前列交易者持倉多空比",
        lambda: fetch_okx_ratio(
            "long-short-position-ratio-contract-top-trader",
            {"instId": "BTC-USDT-SWAP", "period": "1D"},
            "前列交易者持倉多空比",
        ),
    )
    if all_accounts is None:
        all_accounts = safe_ratio("Bybit 全體帳戶多空比", fetch_bybit_account_ratio)
    return {
        "all_accounts": all_accounts,
        "top_accounts": top_accounts,
        "top_positions": top_positions,
    }


def fetch_okx_spot_volume_metrics():
    try:
        response = fetch_json(
            "https://www.okx.com/api/v5/market/candles"
            "?instId=BTC-USDT&bar=1D&limit=100",
            timeout=10,
        )
        if not isinstance(response, dict) or response.get("code") != "0":
            raise ValueError("OKX returned an unsuccessful BTC spot-candle response.")
        candles = response.get("data")
        if not isinstance(candles, list):
            raise ValueError("OKX returned malformed BTC spot candles.")
        daily = []
        for candle in candles:
            try:
                timestamp = datetime.fromtimestamp(
                    float(candle[0]) / 1000, timezone.utc
                )
                close = float(candle[4])
                quote_volume = float(candle[7])
                age = datetime.now(timezone.utc) - timestamp
                if (
                    str(candle[8]) != "1"
                    or not math.isfinite(close)
                    or close <= 0
                    or not math.isfinite(quote_volume)
                    or quote_volume <= 0
                    or age < timedelta(0)
                    or age > timedelta(days=65)
                ):
                    continue
                daily.append({
                    "date": timestamp.date(),
                    "close": close,
                    "quote_volume": quote_volume,
                })
            except (IndexError, TypeError, ValueError, OverflowError, OSError):
                continue
        daily.sort(key=lambda candle: candle["date"])
        if len(daily) < 60 or len({candle["date"] for candle in daily}) != len(daily):
            raise ValueError("OKX returned fewer than 60 valid completed daily candles.")
        if (datetime.now(timezone.utc).date() - daily[-1]["date"]).days > 2:
            raise ValueError("OKX BTC spot-candle history is stale.")

        recent = daily[-30:]
        previous = daily[-60:-30]
        recent_volume = sum(candle["quote_volume"] for candle in recent)
        previous_volume = sum(candle["quote_volume"] for candle in previous)
        if previous_volume <= 0:
            raise ValueError("OKX BTC spot volume baseline is non-positive.")
        return {
            "source": "OKX BTC-USDT 現貨",
            "start_date": recent[0]["date"],
            "end_date": recent[-1]["date"],
            "recent_volume_quote": recent_volume,
            "previous_volume_quote": previous_volume,
            "volume_change_pct": (recent_volume / previous_volume - 1) * 100,
            "price_change_pct": (recent[-1]["close"] / recent[0]["close"] - 1) * 100,
            "daily_history": [
                {"date": candle["date"].isoformat(), "quote_volume": candle["quote_volume"]}
                for candle in daily
            ],
        }
    except Exception as error:
        print(f"OKX BTC spot-volume data unavailable; omitting it: {error}")
        return None


def fetch_blockchain_chart_metrics(chart_name, label):
    try:
        response = fetch_json(
            f"https://api.blockchain.info/charts/{chart_name}"
            "?timespan=70days&format=json",
            timeout=10,
            # Blockchain.com chart endpoints reject unknown query parameters.
            # Do not append the generic cache-busting "_t" parameter.
            cache_bust_param=None,
        )
        if not isinstance(response, dict) or not isinstance(response.get("values"), list):
            raise ValueError(f"Blockchain.com returned malformed {label} history.")
        daily = {}
        for item in response["values"]:
            try:
                timestamp = datetime.fromtimestamp(
                    float(item["x"]), timezone.utc
                )
                value = float(item["y"])
                if not math.isfinite(value) or value < 0:
                    continue
                daily[timestamp.date()] = value
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                continue
        if len(daily) < 40:
            raise ValueError(f"Blockchain.com returned insufficient {label} history.")
        latest_date = max(daily)
        age = datetime.now(timezone.utc) - datetime.combine(
            latest_date, datetime.min.time(), timezone.utc
        )
        if age < timedelta(0) or age > timedelta(days=3):
            raise ValueError(f"Blockchain.com {label} history is stale.")
        recent_start = latest_date - timedelta(days=29)
        baseline_start = latest_date - timedelta(days=59)
        recent = [value for day, value in daily.items() if recent_start <= day <= latest_date]
        previous = [
            value for day, value in daily.items()
            if baseline_start <= day < recent_start
        ]
        if len(recent) < 20 or len(previous) < 20:
            raise ValueError(f"Blockchain.com returned incomplete 30-day {label} windows.")
        recent_average = sum(recent) / len(recent)
        previous_average = sum(previous) / len(previous)
        if previous_average <= 0:
            raise ValueError(f"Blockchain.com {label} baseline is non-positive.")
        return {
            "source": "Blockchain.com",
            "label": label,
            "start_date": recent_start,
            "end_date": latest_date,
            "recent_average": recent_average,
            "previous_average": previous_average,
            "change_pct": (recent_average / previous_average - 1) * 100,
            "history": [
                {"date": day.isoformat(), "value": value}
                for day, value in sorted(daily.items())
            ],
        }
    except Exception as error:
        print(f"Blockchain.com {label} unavailable; omitting it: {error}")
        return None


def fetch_onchain_activity_metrics():
    return {
        "estimated_transfer_volume": fetch_blockchain_chart_metrics(
            "estimated-transaction-volume-usd", "估算鏈上交易量"
        ),
        "transaction_count": fetch_blockchain_chart_metrics(
            "n-transactions", "鏈上交易筆數"
        ),
    }


def describe_long_short_ratio(metric):
    if metric is None:
        return ""
    ratio = metric["ratio"]
    direction = "偏多" if ratio > 1 else "偏空" if ratio < 1 else "中性"
    return (
        f"{metric['source']} {metric['label']} {ratio:.3f}:1（{direction}，"
        f"截至 {metric['timestamp'].strftime('%Y-%m-%d %H:%M UTC')}）"
    )


def format_trader_position_report(metrics):
    if not metrics:
        return ""
    reports = [
        text for text in (
            describe_long_short_ratio(metrics.get("all_accounts")),
            describe_long_short_ratio(metrics.get("top_accounts")),
            describe_long_short_ratio(metrics.get("top_positions")),
        )
        if text
    ]
    if not reports:
        return ""
    return (
        "；".join(reports)
        + "。前列交易者是交易所排名代理，不等同所有鏈上巨鯨；"
        "全體帳戶也不是散戶專屬樣本，多空比不代表現貨買入或吸籌。"
    )


def format_spot_volume_report(metrics):
    if metrics is None:
        return ""
    activity = (
        "放量下跌"
        if metrics["price_change_pct"] < 0 and metrics["volume_change_pct"] >= 20
        else "縮量下跌"
        if metrics["price_change_pct"] < 0 and metrics["volume_change_pct"] <= -20
        else "價格與成交量訊號不一致"
    )
    return (
        f"{metrics['source']}近30日報價成交額 USDT {metrics['recent_volume_quote']:,.0f}，"
        f"較前30日 {metrics['volume_change_pct']:+.2f}%；"
        f"近30日價格變化 {metrics['price_change_pct']:+.2f}%，訊號為「{activity}」。"
    )


def format_onchain_activity_report(metrics):
    reports = []
    for key in ("estimated_transfer_volume", "transaction_count"):
        metric = metrics.get(key) if metrics else None
        if metric is None:
            continue
        if key == "estimated_transfer_volume":
            value_text = f"估算鏈上交易量日均 US${metric['recent_average']:,.0f}"
        else:
            value_text = f"鏈上交易筆數日均 {metric['recent_average']:,.0f} 筆"
        reports.append(
            f"{value_text}，較前30日 {metric['change_pct']:+.2f}%"
            f"（截至 {metric['end_date']}）"
        )
    if not reports:
        return ""
    return (
        "；".join(reports)
        + "。這些是全網活動代理，無法識別地址身分或判定交易所淨流入／流出。"
    )


def format_chip_sentiment_report(fng_value, market_structure, spot_volume):
    if fng_value is None or market_structure is None:
        return ""
    drawdown_pct = market_structure["current_drawdown_pct"]
    if spot_volume is None:
        return (
            f"恐慌貪婪指數 {fng_value}；目前相對90日高點回撤 {drawdown_pct:.2f}%。"
        )
    volume_change_pct = spot_volume["volume_change_pct"]
    if fng_value <= 24 and drawdown_pct <= -10 and volume_change_pct >= 20:
        interpretation = (
            "符合「極度恐慌＋回撤至少10%＋成交額放大至少20%」的恐慌換手特徵；"
            "不能據此斷定是散戶割肉或巨鯨吸籌。"
        )
    elif fng_value <= 24 and drawdown_pct < 0 and volume_change_pct <= -20:
        interpretation = (
            "符合「極度恐慌＋回撤＋成交額萎縮至少20%」的縮量沉澱特徵；"
            "不能據此證明長期持有者惜售或巨鯨吸籌。"
        )
    else:
        interpretation = (
            "未同時符合上述放量投降或縮量沉澱門檻，籌碼方向訊號混合，"
            "不能判定散戶割肉或巨鯨吸籌。"
        )
    return (
        f"恐慌貪婪指數 {fng_value}；目前相對90日高點回撤 {drawdown_pct:.2f}%；"
        f"OKX現貨近30日成交額變化 {volume_change_pct:+.2f}%。"
        f"{interpretation}"
    )


# ── 穩定幣總市值 ──────────────────────────────────────────


def fetch_stablecoin_market_cap_changes():
    url = "https://stablecoins.llama.fi/stablecoincharts/all?stablecoin=1"
    try:
        response = fetch_json(url, timeout=15)
        if not isinstance(response, list) or not response:
            raise ValueError("DefiLlama returned no stablecoin history.")
        daily_totals = {}
        for item in response:
            try:
                timestamp = float(item["date"])
                components = item["totalCirculatingUSD"]
                if not isinstance(components, dict) or not components:
                    continue
                amounts = [float(amount) for amount in components.values()]
                if not all(math.isfinite(amount) and amount >= 0 for amount in amounts):
                    continue
                observed_at = datetime.fromtimestamp(timestamp, timezone.utc)
                daily_totals[observed_at.date()] = sum(amounts)
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                continue
        if not daily_totals:
            raise ValueError("DefiLlama returned no valid stablecoin market-cap records.")
        latest_date = max(daily_totals)
        latest_timestamp = datetime.combine(
            latest_date, datetime.min.time(), timezone.utc
        )
        age = datetime.now(timezone.utc) - latest_timestamp
        if age < timedelta(0) or age > timedelta(hours=36):
            raise ValueError("DefiLlama stablecoin market-cap data is stale.")
        latest_total = daily_totals[latest_date]
        if latest_total <= 0:
            raise ValueError("DefiLlama returned a non-positive stablecoin market cap.")

        changes = {
            "history": [
                {"date": day.isoformat(), "total_usd": daily_totals[day]}
                for day in sorted(daily_totals)[-90:]
            ]
        }
        for days in (7, 30):
            target_date = latest_date - timedelta(days=days)
            if target_date not in daily_totals:
                continue
            previous_date = target_date
            previous_total = daily_totals[previous_date]
            if previous_total <= 0:
                continue
            amount = latest_total - previous_total
            changes[days] = {
                "start_date": previous_date,
                "end_date": latest_date,
                "start_total": previous_total,
                "end_total": latest_total,
                "change_amount": amount,
                "change_pct": amount / previous_total * 100,
            }
        return changes
    except Exception as error:
        print(f"Stablecoin market-cap data unavailable; omitting it: {error}")
        return None


def format_market_structure_report(name, metrics, spot_price):
    drawdown_dates = (
        f"（{metrics['maximum_drawdown_peak_date']} 至 "
        f"{metrics['maximum_drawdown_trough_date']}）"
        if metrics["maximum_drawdown_peak_date"] is not None
        else "（近90日未觀察到回撤）"
    )
    return (
        f"{name}：現價 {presentation.format_usd(spot_price)}；90日高點 {presentation.format_usd(metrics['swing_high'])}"
        f"（{metrics['swing_high_date']}），距該高點 {metrics['days_since_high']} 天，"
        f"目前回撤 {metrics['current_drawdown_pct']:.2f}%；"
        f"90日最大回撤 {metrics['maximum_drawdown_pct']:.2f}%"
        f"{drawdown_dates}；"
        f"30日支撐 {presentation.format_usd(metrics['support'])}、壓力 {presentation.format_usd(metrics['resistance'])}；"
        f"現價相對100日線 {metrics['sma_100_deviation_pct']:+.2f}%、"
        f"相對200日線 {metrics['sma_200_deviation_pct']:+.2f}%"
    )


def format_stablecoin_market_cap_report(changes):
    if not changes:
        return ""
    reports = []
    for days in (7, 30):
        change = changes.get(days)
        if change is None:
            continue
        direction = "增加" if change["change_amount"] >= 0 else "減少"
        reports.append(
            f"近{days}日{direction} US${abs(change['change_amount']):,.0f}"
            f"（{change['change_pct']:+.2f}%）"
        )
    if not reports:
        return ""
    return (
        f"截至 {max(changes[days]['end_date'] for days in (7, 30) if changes.get(days))}："
        + "；".join(reports)
        + "。市值變化不等同於實際流入加密資產。"
    )


def format_oversold_report(events, rsi_series):
    latest_rsi = next(
        (value for value in reversed(rsi_series) if value is not None), None
    )
    if latest_rsi is None:
        return ""
    event_dates = "、".join(
        f"{event['start_date']}（低點 {event['low_date']}，RSI {event['low_rsi']:.1f}）"
        for event in events
    ) or "無"
    state = "目前低於30，屬超賣區" if latest_rsi < 30 else "目前未低於30"
    return (
        f"目前14日 RSI {latest_rsi:.2f}，{state}；近180日 RSI 跌破30共"
        f"{len(events)}個區段，起始日期與區段低點：{event_dates}。"
        "超賣僅是動能狀態描述，不代表價格已見底。"
    )


# ── DCA 歷史資料與帳本 ──────────────────────────────────────────
