"""Market quotes, price history, and historical BTC close providers."""

import calendar
import math
import os
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

from data.news import COINGECKO_IDS, YAHOO_SYMBOLS, fetch_json, vb


def parse_source_datetime(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            return datetime.fromtimestamp(int(stripped), timezone.utc)
        parsed = datetime.fromisoformat(stripped.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    raise ValueError("Missing or invalid source timestamp.")


def normalize_fng_response(response, source_name):
    items = response.get("data")
    if not isinstance(items, list) or not items:
        raise ValueError(f"{source_name} returned no fear-and-greed data.")
    normalized = []
    now_utc = datetime.now(timezone.utc)
    for item in items:
        try:
            value = int(item["value"])
            classification = str(item["value_classification"]).strip()
            timestamp = parse_source_datetime(item["timestamp"])
            age = now_utc - timestamp
            if not 0 <= value <= 100 or not classification:
                raise ValueError("Invalid fear-and-greed value or classification.")
            if age < timedelta(0) or age > timedelta(hours=36):
                raise ValueError("Fear-and-greed data is future-dated or older than 36h.")
            normalized.append({
                "value": str(value),
                "value_classification": classification,
                "timestamp": timestamp,
                "source": source_name,
                "observed_at_utc": timestamp.isoformat().replace("+00:00", "Z"),
                "observed_at_tw": timestamp.astimezone(ZoneInfo("Asia/Taipei")).isoformat(),
                "data_date_utc": timestamp.date().isoformat(),
                "age_minutes": max(0, int(age.total_seconds() // 60)),
            })
        except (KeyError, OSError, TypeError, ValueError, OverflowError) as error:
            print(f"Discarding invalid {source_name} fear-and-greed record: {error}")
    if not normalized:
        raise ValueError(f"{source_name} returned no fresh valid fear-and-greed records.")
    normalized.sort(key=lambda item: item["timestamp"], reverse=True)
    return normalized[0], normalized[1] if len(normalized) > 1 else None


def fetch_fear_and_greed():
    alternative_url = "".join(["https", "://", "api.alternative.", "me", "/fng/?limit=2"])
    try:
        return normalize_fng_response(fetch_json(alternative_url), "Alternative.me")
    except Exception as error:
        print(f"Primary fear-and-greed API failed validation: {error}")

    cmc_api_key = os.environ.get("COINMARKETCAP_API_KEY", "").strip()
    if not cmc_api_key:
        print(
            "Fear-and-greed backup unavailable: COINMARKETCAP_API_KEY is not configured; "
            "the indicator will be omitted rather than replaced with a stale value."
        )
        return None, None
    cmc_url = "https://pro-api.coinmarketcap.com/v3/fear-and-greed/historical?start=1&limit=2"
    try:
        return normalize_fng_response(
            fetch_json(
                cmc_url,
                headers={"X-CMC_PRO_API_KEY": cmc_api_key},
            ),
            "CoinMarketCap",
        )
    except Exception as error:
        print(f"Backup fear-and-greed API failed validation: {error}")
        return None, None


# ── 行情報價與 K 線歷史 ──────────────────────────────────────────


def validate_market_series(candles, interval, minimum_count, source_name):
    if not isinstance(candles, list) or len(candles) < minimum_count:
        raise ValueError(
            f"{source_name} returned fewer than {minimum_count} {interval} candles."
        )
    closes = []
    for candle in candles:
        try:
            close = float(candle[4])
        except (IndexError, TypeError, ValueError) as error:
            raise ValueError(f"{source_name} returned a malformed candle.") from error
        if not math.isfinite(close) or close <= 0:
            raise ValueError(f"{source_name} returned a non-positive or invalid close.")
        closes.append(close)
    try:
        last_open_time = datetime.fromtimestamp(float(candles[-1][0]) / 1000, timezone.utc)
    except (IndexError, TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"{source_name} returned an invalid candle timestamp.") from error
    max_age = timedelta(days=9 if interval == "1w" else 2)
    candle_age = datetime.now(timezone.utc) - last_open_time
    if candle_age < timedelta(minutes=-5) or candle_age > max_age:
        raise ValueError(f"{source_name} returned stale or future-dated {interval} candles.")
    return closes


def fetch_yahoo_market_series(symbol, interval):
    period = "5y" if interval in ("1w", "1wk") else "2y"
    yahoo_interval = "1wk" if interval == "1w" else interval
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{quote(symbol, safe='')}?range={period}&interval={yahoo_interval}"
    )
    response = fetch_json(url, timeout=30)
    chart = response.get("chart", {})
    if chart.get("error"):
        raise RuntimeError(f"Yahoo Finance error for {symbol}: {chart['error']}")
    results = chart.get("result") or []
    if not results:
        raise RuntimeError(f"Yahoo Finance returned no {interval} prices for {symbol}.")
    result = results[0]
    timestamps = result.get("timestamp", [])
    closes = result.get("indicators", {}).get("quote", [{}])[0].get("close", [])
    candles = [
        [timestamp * 1000, None, None, None, close]
        for timestamp, close in zip(timestamps, closes)
        if close is not None
    ]
    return candles


def fetch_market_series(symbol, interval, limit):
    minimum_count = min(limit, 200) if limit >= 200 else 2
    try:
        end_time = int(time.time() * 1000)
        candles = fetch_json(
            f"{vb}?symbol={symbol}&interval={interval}&limit={limit}"
            f"&endTime={end_time}",
            cache_bust_param=None,
        )
        return validate_market_series(candles, interval, minimum_count, "Binance")
    except Exception as primary_error:
        print(
            f"Binance {symbol} {interval} data failed validation; "
            f"querying Yahoo Finance in real time: {primary_error}"
        )
        try:
            candles = fetch_yahoo_market_series(YAHOO_SYMBOLS[symbol], interval)
            return validate_market_series(
                candles, interval, minimum_count, "Yahoo Finance"
            )
        except Exception as backup_error:
            raise RuntimeError(
                f"No fresh valid {interval} market series for {symbol}; "
                f"Binance error: {primary_error}; Yahoo Finance error: {backup_error}"
            ) from backup_error


def validate_market_quote(price, change_pct, observed_at, symbol, source_name):
    if not math.isfinite(price) or price <= 0:
        raise ValueError(f"{source_name} returned an invalid {symbol} price.")
    if not math.isfinite(change_pct) or abs(change_pct) > 80:
        raise ValueError(f"{source_name} returned an implausible {symbol} 24h change.")
    age = datetime.now(timezone.utc) - observed_at
    if age < timedelta(minutes=-5) or age > timedelta(minutes=20):
        raise ValueError(f"{source_name} returned a stale or future-dated {symbol} quote.")
    return price, change_pct


def fetch_yahoo_quote(symbol):
    yahoo_symbol = YAHOO_SYMBOLS[symbol]
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{quote(yahoo_symbol, safe='')}?range=2d&interval=1m"
    )
    response = fetch_json(url, timeout=30)
    chart = response.get("chart", {})
    if chart.get("error") or not chart.get("result"):
        raise RuntimeError(f"Yahoo Finance returned no quote for {yahoo_symbol}.")
    result = chart["result"][0]
    meta = result.get("meta", {})
    quote_data = result.get("indicators", {}).get("quote", [{}])[0]
    timestamps = result.get("timestamp", [])
    closes = quote_data.get("close", [])
    valid_quotes = [
        (int(timestamp), float(close))
        for timestamp, close in zip(timestamps, closes)
        if close is not None and math.isfinite(float(close)) and float(close) > 0
    ]
    if not valid_quotes:
        raise ValueError(f"Yahoo Finance returned no valid {yahoo_symbol} prices.")
    latest_timestamp, price = valid_quotes[-1]
    previous_close = float(meta.get("chartPreviousClose") or meta.get("previousClose") or 0)
    if previous_close <= 0 or not math.isfinite(previous_close):
        raise ValueError(f"Yahoo Finance returned no valid prior close for {yahoo_symbol}.")
    change_pct = (price / previous_close - 1) * 100
    observed_at = datetime.fromtimestamp(latest_timestamp, timezone.utc)
    return validate_market_quote(
        price, change_pct, observed_at, symbol, "Yahoo Finance"
    )


def fetch_coingecko_quotes():
    ids = ",".join(COINGECKO_IDS.values())
    url = (
        "https://api.coingecko.com/api/v3/simple/price"
        f"?ids={ids}&vs_currencies=usd&include_24hr_change=true"
        "&include_last_updated_at=true"
    )
    return fetch_json(url, timeout=30)


def fetch_market_quote(symbol, primary_quotes):
    try:
        quote_data = primary_quotes[COINGECKO_IDS[symbol]]
        price = float(quote_data["usd"])
        change_pct = float(quote_data["usd_24h_change"])
        observed_at = datetime.fromtimestamp(
            float(quote_data["last_updated_at"]), timezone.utc
        )
        return validate_market_quote(
            price, change_pct, observed_at, symbol, "CoinGecko"
        )
    except Exception as primary_error:
        print(
            f"CoinGecko {symbol} quote failed validation; querying Yahoo Finance "
            f"in real time: {primary_error}"
        )
        try:
            return fetch_yahoo_quote(symbol)
        except Exception as backup_error:
            raise RuntimeError(
                f"No fresh valid quote for {symbol}; CoinGecko error: {primary_error}; "
                f"Yahoo Finance error: {backup_error}"
            ) from backup_error


def validate_daily_history(candles, source_name, minimum_count=200):
    if not isinstance(candles, list) or len(candles) < minimum_count:
        raise ValueError(
            f"{source_name} returned fewer than {minimum_count} daily candles."
        )
    history = []
    previous_timestamp = None
    for candle in candles:
        try:
            timestamp = float(candle["timestamp"])
            high = float(candle["high"])
            low = float(candle["low"])
            close = float(candle["close"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{source_name} returned a malformed daily candle.") from error
        if (
            not all(math.isfinite(value) for value in (timestamp, high, low, close))
            or min(high, low, close) <= 0
            or high < close
            or low > close
            or (previous_timestamp is not None and timestamp <= previous_timestamp)
        ):
            raise ValueError(f"{source_name} returned an invalid daily candle.")
        observed_at = datetime.fromtimestamp(timestamp, timezone.utc)
        if observed_at > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError(f"{source_name} returned a future-dated daily candle.")
        history.append({
            "date": observed_at.date(),
            "timestamp": timestamp,
            "high": high,
            "low": low,
            "close": close,
        })
        previous_timestamp = timestamp
    if datetime.now(timezone.utc) - datetime.fromtimestamp(
        history[-1]["timestamp"], timezone.utc
    ) > timedelta(days=2):
        raise ValueError(f"{source_name} returned stale daily candles.")
    return history


def fetch_yahoo_daily_history(symbol):
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{quote(symbol, safe='')}?range=2y&interval=1d"
    )
    response = fetch_json(url, timeout=30)
    chart = response.get("chart", {})
    if chart.get("error"):
        raise RuntimeError(f"Yahoo Finance error for {symbol}: {chart['error']}")
    results = chart.get("result") or []
    if not results:
        raise RuntimeError(f"Yahoo Finance returned no daily prices for {symbol}.")
    result = results[0]
    timestamps = result.get("timestamp", [])
    quote_data = result.get("indicators", {}).get("quote", [{}])[0]
    highs = quote_data.get("high", [])
    lows = quote_data.get("low", [])
    closes = quote_data.get("close", [])
    candles = [
        {
            "timestamp": timestamp,
            "high": high,
            "low": low,
            "close": close,
        }
        for timestamp, high, low, close in zip(timestamps, highs, lows, closes)
        if high is not None and low is not None and close is not None
    ]
    return candles[-365:]


def fetch_daily_history(symbol):
    try:
        end_time = int(time.time() * 1000)
        candles = fetch_json(
            f"{vb}?symbol={symbol}&interval=1d&limit=365&endTime={end_time}",
            timeout=30,
            cache_bust_param=None,
        )
        normalized_candles = [
            {
                "timestamp": float(candle[0]) / 1000,
                "high": candle[2],
                "low": candle[3],
                "close": candle[4],
            }
            for candle in candles
        ]
        return validate_daily_history(normalized_candles, "Binance")
    except Exception as primary_error:
        print(
            f"Binance {symbol} daily history failed validation; "
            f"querying Yahoo Finance in real time: {primary_error}"
        )
        try:
            yahoo_symbol = YAHOO_SYMBOLS[symbol]
            candles = fetch_yahoo_daily_history(yahoo_symbol)
            return validate_daily_history(candles, "Yahoo Finance")
        except Exception as backup_error:
            raise RuntimeError(
                f"No fresh valid daily history for {symbol}; "
                f"Binance error: {primary_error}; Yahoo Finance error: {backup_error}"
            ) from backup_error


def fetch_yahoo_daily_closes(symbol, start_date, end_date):
    start_ts = calendar.timegm(
        datetime(start_date.year, start_date.month, start_date.day, tzinfo=timezone.utc).timetuple()
    )
    end_date_exclusive = end_date + timedelta(days=1)
    end_ts = calendar.timegm(
        datetime(
            end_date_exclusive.year,
            end_date_exclusive.month,
            end_date_exclusive.day,
            tzinfo=timezone.utc,
        ).timetuple()
    )
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{quote(symbol, safe='')}?period1={start_ts}&period2={end_ts}&interval=1d"
    )
    response = fetch_json(url, timeout=30)
    chart = response.get("chart", {})
    if chart.get("error"):
        raise RuntimeError(f"Yahoo Finance error for {symbol}: {chart['error']}")
    results = chart.get("result") or []
    if not results:
        raise RuntimeError(f"Yahoo Finance returned no daily prices for {symbol}.")
    result = results[0]
    exchange_timezone = ZoneInfo(result.get("meta", {}).get("exchangeTimezoneName", "UTC"))
    closes = result["indicators"]["quote"][0]["close"]
    return {
        datetime.fromtimestamp(timestamp, timezone.utc)
        .astimezone(exchange_timezone)
        .date(): float(close)
        for timestamp, close in zip(result.get("timestamp", []), closes)
        if close is not None
    }


def _positive_price(value):
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(price) or price <= 0:
        return None
    return price


def _yahoo_nearest_btc_close(target_date):
    closes = fetch_yahoo_daily_closes(
        "BTC-USD",
        target_date - timedelta(days=3),
        target_date + timedelta(days=3),
    )
    exact = _positive_price(closes.get(target_date))
    if exact is not None:
        return exact
    ranked = []
    for day, close in closes.items():
        price = _positive_price(close)
        if price is None:
            continue
        distance = abs((day - target_date).days)
        if distance <= 3:
            ranked.append((distance, day, price))
    if not ranked:
        return None
    ranked.sort(key=lambda item: (item[0], item[1]))
    return ranked[0][2]


def _binance_btc_daily_close(target_date):
    start = datetime(
        target_date.year, target_date.month, target_date.day, tzinfo=timezone.utc
    )
    end = start + timedelta(days=1)
    start_ms = int(start.timestamp() * 1000)
    end_ms = int(end.timestamp() * 1000) - 1
    url = (
        "https://api.binance.com/api/v3/klines"
        f"?symbol=BTCUSDT&interval=1d&startTime={start_ms}&endTime={end_ms}&limit=5"
    )
    candles = fetch_json(url, timeout=20, cache_bust_param=None)
    if not isinstance(candles, list):
        return None
    best_price = None
    best_distance = None
    for candle in candles:
        try:
            open_day = datetime.fromtimestamp(int(candle[0]) / 1000, timezone.utc).date()
        except (IndexError, TypeError, ValueError, OverflowError, OSError):
            continue
        price = _positive_price(candle[4] if len(candle) > 4 else None)
        distance = abs((open_day - target_date).days)
        if price is None or distance > 1:
            continue
        if best_price is None or distance < best_distance:
            best_price = price
            best_distance = distance
    return best_price


def _coingecko_btc_history_close(target_date):
    date_param = target_date.strftime("%d-%m-%Y")
    url = (
        "https://api.coingecko.com/api/v3/coins/bitcoin/history"
        f"?date={quote(date_param)}&localization=false"
    )
    payload = fetch_json(url, timeout=20, cache_bust_param=None)
    if not isinstance(payload, dict):
        return None
    market = payload.get("market_data")
    if not isinstance(market, dict):
        return None
    current_price = market.get("current_price")
    if not isinstance(current_price, dict):
        return None
    return _positive_price(current_price.get("usd"))


def fetch_historical_btc_close(date_str, fallback_current_price):
    """依 Yahoo、Binance、CoinGecko、近 3 日即時價取得 BTC 收盤價，不拋 RuntimeError。"""
    target_date = datetime.fromisoformat(str(date_str)).date()
    sources = (
        ("Yahoo Finance", lambda: _yahoo_nearest_btc_close(target_date)),
        ("Binance", lambda: _binance_btc_daily_close(target_date)),
        ("CoinGecko", lambda: _coingecko_btc_history_close(target_date)),
    )
    for name, getter in sources:
        try:
            price = getter()
        except Exception as error:
            print(f"[DCA] {name} 歷史收盤價失敗 ({date_str}): {error}")
            continue
        if price is not None:
            print(f"[DCA] {name} 取得 {date_str} BTC 收盤價 {price}")
            return price

    today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    age_days = abs((today - target_date).days)
    fallback = _positive_price(fallback_current_price)
    if age_days <= 3 and fallback is not None:
        print(
            f"[DCA] 歷史收盤價來源暫時無回應，{date_str} 距離現在 {age_days} 天，"
            f"改用即時 BTC 價格 {fallback} 作為該筆每月 25 日定投成交價。"
        )
        return fallback
    print(
        f"[DCA] 無法取得 {date_str} 的 BTC 歷史收盤價（距離 {age_days} 天），"
        "略過該筆以免中斷製片。"
    )
    return None
