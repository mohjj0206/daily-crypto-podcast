"""BTC MVRV Z-Score retrieval, validation, and cache handling."""

import html
import json
import math
import os
import re
import statistics
from datetime import datetime, timedelta, timezone

import presentation
from data.news import fetch_bytes, fetch_json


def fetch_btc_mvrv(drawdown_pct=None):
    """以 CoinMetrics 歷史市值與 MVRV 推實現市值計算真實 MVRV Z-Score，不以回撤代理值冒充。

    CapRealUSD 在 CoinMetrics Community API 已回 403（付費指標），改抓免費的
    CapMVRVCur（MVRV = 市值 / 實現市值），實現市值 = 市值 / MVRV 推得。
    """
    cache_path = os.path.join("cache", "mvrv_zscore_cache.json")
    coinmetrics_url = (
        "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
        "?assets=btc&metrics=CapMrktCurUSD,CapMVRVCur&frequency=1d"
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
                mvrv_ratio = float(row.get("CapMVRVCur"))
            except (TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(mvrv_ratio) or mvrv_ratio <= 0:
                continue
            # 實現市值 = 市值 / MVRV（CapRealUSD 付費牆 403 的替代算法）
            realized_cap = market_cap / mvrv_ratio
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
            "CoinMetrics CapMrktCurUSD / CapMVRVCur（實現市值=市值/MVRV 推得）",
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
