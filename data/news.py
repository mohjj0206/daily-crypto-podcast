"""RSS collection, freshness filtering, and news full-text extraction."""

import html
import re
import json
import time
import calendar
import urllib.request
import socket
from urllib.error import HTTPError, URLError
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import feedparser

from scripts.production_rules import daily_rules

# ── 正則關鍵字與常數 ──────────────────────────────────────────

AI_PURE_TITLE_KEYWORDS = re.compile(
    r"ChatGPT|OpenAI|Claude|Anthropic|DeepSeek|Sora|Midjourney|Copilot|"
    r"Perplexity|Grok|xAI|Mistral|黃仁勳|英偉達|輝達|Nvidia|"
    r"(?:Google\s+)?Gemini(?!\s*[）\)]?\s*(?:交易所|Trust|Earn|雙子星))|"
    r"大語言模型|大模型|生成式\s*AI|人工智慧|人工智能",
    re.IGNORECASE,
)

AI_CONTENT_KEYWORDS = re.compile(
    r"ChatGPT|OpenAI|Claude|Anthropic|DeepSeek|Sora|Midjourney|Copilot|"
    r"Perplexity|Grok|xAI|Mistral|LLM|大語言模型|大模型|生成式\s*AI|"
    r"人工智慧|人工智能|機器學習|算力|GPU|黃仁勳|英偉達|輝達|Nvidia|"
    r"(?:Google\s+)?Gemini(?!\s*[）\)]?\s*(?:交易所|Trust|Earn|雙子星))",
    re.IGNORECASE,
)

CRYPTO_SPECIFIC_KEYWORDS = re.compile(
    r"比特幣|比特币|以太坊|以太幣|以太币|加密貨幣|加密货币|加密資產|加密市場|加密市场|"
    r"幣圈|币圈|虛擬貨幣|虚拟货币|區塊鏈|区块链|Web3|DeFi|NFT|DAO|鏈上|链上|"
    r"跨鏈|跨链|公鏈|公链|去中心化|智能合約|智能合约|錢包|钱包|私鑰|助記詞|"
    r"質押|质押|挖礦|挖矿|空投|airdrop|銘文|符文|迷因幣|MEME幣|山寨幣|穩定幣|稳定币|"
    r"交易所|CEX|DEX|"
    r"(?<![A-Za-z0-9])(?:BTC|ETH|USDT|USDC|USDE|SOL|XRP|ADA|DOGE|WLD|FET|RENDER|RNDR|TAO)(?![A-Za-z0-9])|"
    r"幣安|Binance|OKX|Coinbase|Bybit|火幣|HTX|Bitget|Kraken|Uniswap|Vitalik|V神|"
    r"Worldcoin|Bittensor|合約清算|爆倉",
    re.IGNORECASE,
)

LLM_TOKEN_PATTERN = re.compile(
    r"(?:\d+\s*[萬kKmM]?\s*(?:個)?代[幣币]|每(?:百萬|千)?代[幣币]|代[幣币](?:費用|價格|消耗|成本|上限)|"
    r"上下文(?:長度)?.*?代[幣币]|token\s*代[幣币]|輸入代[幣币]|輸出代[幣币])",
    re.IGNORECASE,
)

CORE_NEWS_KEYWORDS = re.compile(
    r"比特幣|比特币|以太坊|以太幣|以太币|加密貨幣|加密货币|區塊鏈|区块链|"
    r"穩定幣|稳定币|交易所|巨鯨|巨鲸|鏈上|链上|代幣|代币|監管|监管|"
    r"聯準會|联准会|美聯儲|美联储|升息|降息|利率|通膨|通胀|總體經濟|"
    r"宏觀經濟|宏观经济|金融監管|金融监管|金融市場|金融市场|貨幣政策|货币政策|"
    r"經濟數據|经济数据|央行|美債|美债|國債|国债|數位資產|数字资产|"
    r"(?<![A-Z0-9])(?:BTC|ETH|USDT|USDC|USDE|SOL|XRP|ADA|ETF|SEC|NFT|CPI|PCE|GDP)(?![A-Z0-9])|"
    r"bitcoin|ethereum|cryptocurrency|crypto|blockchain|web3|defi|stablecoin|"
    r"solana|ripple|tokenization|digital assets?|federal reserve|interest rates?|"
    r"(?<![A-Z0-9])Fed(?![A-Z0-9])|rate hikes?|rate cuts?|monetary policy|"
    r"inflation|macroeconomics|economic data|financial regulation|"
    r"exchange|whale|on[- ]chain",
    re.IGNORECASE,
)

YAHOO_SYMBOLS = {
    "BTCUSDT": "BTC-USD",
    "ETHUSDT": "ETH-USD",
    "SOLUSDT": "SOL-USD",
    "XRPUSDT": "XRP-USD",
    "ADAUSDT": "ADA-USD",
    "ZECUSDT": "ZEC-USD",
}

COINGECKO_IDS = {
    "BTCUSDT": "bitcoin",
    "ETHUSDT": "ethereum",
    "SOLUSDT": "solana",
    "XRPUSDT": "ripple",
    "ADAUSDT": "cardano",
    "ZECUSDT": "zcash",
}

binance_api = "".join(["https", "://", "data-api.binance.", "vision", "/api/v3"])
vb = f"{binance_api}/klines"


# ── 網路請求與快取工具 ──────────────────────────────────────────

def cache_busted_url(url, parameter="_t"):
    if parameter is None:
        return url
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{parameter}={int(time.time() * 1000)}"


def fetch_bytes(url, timeout=15, headers=None, cache_bust_param="_t"):
    request_headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
        "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Pragma": "no-cache",
    }
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(
        cache_busted_url(url, cache_bust_param),
        headers=request_headers,
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_json(url, timeout=15, headers=None, cache_bust_param="_t"):
    return json.loads(
        fetch_bytes(url, timeout, headers, cache_bust_param).decode("utf-8")
    )


# ── 新聞過濾邏輯 ──────────────────────────────────────────

def is_pure_ai_news(entry):
    title = str(entry.get("title", ""))
    summary = str(entry.get("summary", ""))
    description = str(entry.get("description", ""))
    full_text = f"{title} {summary} {description}"

    if not (AI_PURE_TITLE_KEYWORDS.search(title) or AI_CONTENT_KEYWORDS.search(full_text)):
        return False

    title_has_crypto = bool(CRYPTO_SPECIFIC_KEYWORDS.search(title))
    text_without_llm_tokens = LLM_TOKEN_PATTERN.sub("", full_text)
    crypto_matches_in_body = set(CRYPTO_SPECIFIC_KEYWORDS.findall(text_without_llm_tokens))

    if AI_PURE_TITLE_KEYWORDS.search(title) and not title_has_crypto:
        if len(crypto_matches_in_body) < 2:
            return True

    if len(crypto_matches_in_body) == 0 and not title_has_crypto:
        return True

    return False


def is_core_crypto_news(entry):
    if is_pure_ai_news(entry):
        return False
    content = " ".join(
        str(entry.get(field, ""))
        for field in ("title", "summary", "description")
    )
    return bool(CORE_NEWS_KEYWORDS.search(content))


def published_datetime(entry, tw_tz):
    # Atom、RSS 及部分新聞站使用不同時間欄位；不可只認 published。
    published = (
        entry.get("published_parsed")
        or entry.get("updated_parsed")
        or entry.get("created_parsed")
        or entry.get("date_parsed")
    )
    if not published:
        return None
    try:
        timestamp = calendar.timegm(published)
        if timestamp <= 0:
            return None
        return datetime.fromtimestamp(timestamp, timezone.utc).astimezone(tw_tz)
    except (OverflowError, TypeError, ValueError):
        return None


def filter_recent_entries(source_entries, now_utc, tw_tz):
    freshness_hours = daily_rules()["rss_freshness_hours"]
    cutoff = now_utc - timedelta(hours=freshness_hours)
    valid_entries = []
    discarded = {"invalid": 0, "future": 0, "stale": 0, "pure_ai": 0, "off_topic": 0}
    for source in source_entries:
        for entry in source:
            published_at = published_datetime(entry, tw_tz)
            if published_at is None:
                discarded["invalid"] += 1
                continue
            published_utc = published_at.astimezone(timezone.utc)
            if published_utc > now_utc:
                discarded["future"] += 1
                continue
            if published_utc < cutoff:
                discarded["stale"] += 1
                continue
            if is_pure_ai_news(entry):
                discarded["pure_ai"] += 1
                continue
            if not is_core_crypto_news(entry):
                discarded["off_topic"] += 1
                continue
            valid_entries.append((published_at, entry))
    return valid_entries, discarded


def _load_rss_source_configs():
    """從單一設定檔載入所有啟用 RSS；避免主要新聞流程只讀固定兩個網址。"""
    config_path = Path(__file__).resolve().parent.parent / "knowledge_base" / "custom_sources.json"
    try:
        with config_path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"RSS source config unavailable; using core fallback feeds: {error}")
        return [
            {"id": "blocktempo", "name": "BlockTempo", "url": "https://www.blocktempo.com/feed/"},
            {"id": "blockcast", "name": "Blockcast", "url": "https://blockcast.it/feed/"},
        ]
    sources = payload if isinstance(payload, list) else payload.get("sources", [])
    enabled = [
        source for source in sources
        if isinstance(source, dict)
        and source.get("enabled") is True
        and str(source.get("type", "")).lower() == "rss"
        and str(source.get("url", "")).startswith(("https://", "http://"))
    ]
    return sorted(enabled, key=lambda source: int(source.get("priority") or 100))


def _fetch_one_rss_source(source):
    source_id = source.get("id") or source.get("name") or source.get("url")
    url = str(source["url"])
    transient_http_codes = {408, 425, 429, 500, 502, 503, 504}
    last_error = None
    for attempt in range(2):
        try:
            raw = fetch_bytes(
                url, timeout=20, cache_bust_param=None,
                headers={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*;q=0.8"},
            )
            feed = feedparser.parse(raw)
            items = list(feed.entries or [])
            if feed.bozo:
                print(f"[RSS] {source_id}: parser warning but kept {len(items)} entries: {feed.bozo_exception}")
            if not items:
                return source, [], f"empty feed (bozo={bool(feed.bozo)})"
            return source, items, None
        except HTTPError as error:
            last_error = error
            if error.code not in transient_http_codes or attempt == 1:
                break
        except (URLError, TimeoutError, socket.timeout) as error:
            last_error = error
            if attempt == 1:
                break
        except Exception as error:
            return source, [], str(error)
        time.sleep(1.0 + attempt)
    return source, [], str(last_error or "unknown RSS fetch error")

def _rss_entry_key(entry):
    link = str(entry.get("link") or entry.get("id") or "").strip()
    if link:
        return link.split("#", 1)[0].split("?", 1)[0].rstrip("/").lower()
    return re.sub(r"\s+", " ", str(entry.get("title") or "")).strip().lower()


_EVENT_STOP_WORDS = {
    "bitcoin", "ethereum", "crypto", "cryptocurrency", "blockchain",
    "market", "markets", "price", "prices", "today", "latest", "update",
    "news", "report", "says", "said", "the", "and", "for", "with", "from",
    "after", "before", "over", "under", "into", "amid", "as", "to", "of",
    "in", "on", "a", "an", "is", "are", "by", "at", "its", "their",
    "比特幣", "比特币", "以太坊", "加密貨幣", "加密货币", "市場", "市场",
    "價格", "价格", "今日", "最新", "消息", "報導", "报道", "宣布",
    "表示", "指出", "分析", "行情", "再度", "持續", "持续",
}


def _event_title_terms(title):
    """Build language-neutral headline terms without external NLP dependencies."""
    normalized = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", str(title or "").lower())
    terms = set()
    for token in re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]+", normalized):
        if token in _EVENT_STOP_WORDS:
            continue
        if re.fullmatch(r"[\u4e00-\u9fff]+", token):
            if len(token) == 1:
                continue
            terms.update(token[index:index + 2] for index in range(len(token) - 1))
        else:
            terms.add(token)
    return terms


def _event_title_similarity(left, right):
    left_terms = _event_title_terms(left)
    right_terms = _event_title_terms(right)
    if not left_terms or not right_terms:
        return 0.0
    shared = len(left_terms & right_terms)
    if shared < 3:
        return 0.0
    union = len(left_terms | right_terms)
    jaccard = shared / max(1, union)
    containment = shared / max(1, min(len(left_terms), len(right_terms)))
    return max(jaccard, containment)


def _event_quality(item):
    entry = item[1] if isinstance(item, tuple) and len(item) == 2 else item
    if not isinstance(entry, dict):
        return 0
    body_chars = len(_html_to_text(str(entry.get("full_text") or "")))
    summary_chars = len(_html_to_text(str(entry.get("summary") or entry.get("description") or "")))
    title_terms = len(_event_title_terms(entry.get("title") or ""))
    return min(body_chars, 5000) + min(summary_chars, 800) * 2 + title_terms * 8


def cluster_news_events(entries, similarity_threshold=0.48):
    """Collapse syndicated headlines into events while retaining corroborating sources."""
    clusters = []
    for published_at, entry in sorted(entries or [], key=lambda item: item[0], reverse=True):
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("title") or "").strip()
        match = None
        match_score = 0.0
        for cluster in clusters:
            score = max(
                _event_title_similarity(title, str(member.get("title") or ""))
                for member in cluster["members"]
            )
            if score >= similarity_threshold and score > match_score:
                match, match_score = cluster, score
        if match is None:
            clusters.append({"published_at": published_at, "members": [entry]})
        else:
            match["members"].append(entry)
            if published_at > match["published_at"]:
                match["published_at"] = published_at

    result = []
    for cluster in clusters:
        members = cluster["members"]
        representative = max(members, key=_event_quality)
        merged = dict(representative)
        source_names = sorted({
            str(member.get("source_name") or "unknown")
            for member in members
        })
        merged["event_source_count"] = len(source_names)
        merged["event_sources"] = source_names
        merged["event_duplicate_titles"] = [
            str(member.get("title") or "") for member in members
            if member is not representative
        ]
        merged["event_links"] = [
            str(member.get("link") or member.get("url") or "")
            for member in members
            if member.get("link") or member.get("url")
        ]
        merged["event_cluster_size"] = len(members)
        result.append((cluster["published_at"], merged))
    return sorted(result, key=lambda item: item[0], reverse=True)


MIN_RSS_ARTICLES = 5
MIN_RSS_PUBLISHERS = 3
MAX_ARTICLES_PER_PUBLISHER = 4


def fetch_rss_news(tw_tz):
    """並行收集設定檔中全部啟用 RSS；未達新聞量與來源多樣性門檻即拒絕製片。"""
    sources = _load_rss_source_configs()
    if not sources:
        raise RuntimeError(
            "RSS 新聞品質門檻未通過：沒有任何啟用的 RSS 來源設定；已停止製片與上傳。"
        )

    with ThreadPoolExecutor(max_workers=min(8, len(sources))) as executor:
        fetched = list(executor.map(_fetch_one_rss_source, sources))

    now_utc = datetime.now(timezone.utc)
    valid_entries = []
    discarded_total = {"invalid": 0, "future": 0, "stale": 0, "pure_ai": 0, "off_topic": 0}
    success_sources = 0
    raw_entry_total = 0
    seen = set()
    for source, source_items, error in fetched:
        source_id = source.get("id") or source.get("name") or source.get("url")
        if error:
            print(f"[RSS] {source_id}: FAILED - {error}")
            continue
        success_sources += 1
        raw_entry_total += len(source_items)
        accepted, discarded = filter_recent_entries([source_items], now_utc, tw_tz)
        for key in discarded_total:
            discarded_total[key] += discarded[key]
        unique_accepted = []
        for published_at, entry in accepted:
            key = _rss_entry_key(entry)
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            try:
                entry["source_name"] = str(source.get("name") or source_id)
                entry["source_url"] = str(source.get("url") or "")
            except (TypeError, AttributeError):
                pass
            unique_accepted.append((published_at, entry))
        print(f"[RSS] {source_id}: fetched={len(source_items)}, fresh_crypto={len(unique_accepted)}, discarded={sum(discarded.values())}")
        valid_entries.extend(unique_accepted)

    rules = daily_rules()
    min_articles = rules["rss_min_articles"]
    min_publishers = rules["rss_min_publishers"]
    max_per_publisher = rules["rss_max_per_publisher"]
    candidate_limit = rules["rss_candidate_limit"]

    # Exact URL deduplication cannot detect syndicated coverage with different URLs.
    # Cluster semantically similar headlines before the editorial quota is applied.
    unique_event_entries = cluster_news_events(valid_entries)
    print(
        f"[RSS Event Clustering] {len(valid_entries)} unique URLs -> "
        f"{len(unique_event_entries)} distinct event candidates; "
        f"{len(valid_entries) - len(unique_event_entries)} syndicated duplicates grouped."
    )

    # Prefer substantive source text and cross-publisher corroboration, then freshness.
    def event_priority(item):
        published_at, entry = item
        return (
            int(entry.get("event_source_count") or 1),
            _event_quality(item),
            published_at.timestamp() if hasattr(published_at, "timestamp") else 0,
        )

    ranked_events = sorted(unique_event_entries, key=event_priority, reverse=True)
    entries = []
    publisher_counts = {}
    for published_at, entry in ranked_events:
        event_publishers = entry.get("event_sources") or [
            str(entry.get("source_name") or "unknown")
        ]
        additions = [name for name in event_publishers
                     if publisher_counts.get(name, 0) < max_per_publisher]
        if not additions:
            continue
        entries.append((published_at, entry))
        for publisher in additions:
            publisher_counts[publisher] = publisher_counts.get(publisher, 0) + 1
        if len(entries) >= candidate_limit:
            break

    failed_sources = len(sources) - success_sources
    publisher_count = len(publisher_counts)
    print(
        f"RSS collection: {success_sources}/{len(sources)} sources responded; "
        f"{raw_entry_total} raw entries; {len(valid_entries)} unique fresh crypto entries; "
        f"{len(entries)} selected from {publisher_count} publishers. "
        f"Failed sources={failed_sources}. Discarded={discarded_total}."
    )
    print(f"[RSS Editorial Gate] required: >= {min_articles} articles from >= {min_publishers} publishers.")
    if len(entries) < min_articles or publisher_count < min_publishers:
        failed = (
            f"articles={len(entries)}/{min_articles}, "
            f"publishers={publisher_count}/{min_publishers}, "
            f"responding_feeds={success_sources}/{len(sources)}"
        )
        print(f"[RSS Editorial Gate] FAILED: {failed}. Refusing to generate a video.")
        raise RuntimeError(
            "RSS 新聞品質門檻未通過，已停止製片與上傳；"
            f"本次有效即時新聞不足（{failed}）。不得以舊聞、虛構資料或行情內容補足。"
        )
    print(f"[RSS Editorial Gate] PASSED: {len(entries)} fresh articles from {publisher_count} independent publishers.")
    return entries

_NEWS_BODY_PATTERNS = (
    r"(?is)<article\b[^>]*>(.*?)</article>",
    r'(?is)<(?:div|section|article|main)\b[^>]*class=["\'][^"\']*article[^"\']*["\'][^>]*>(.*?)</(?:div|section|article|main)>',
    r'(?is)<(?:div|section|article|main)\b[^>]*class=["\'][^"\']*content[^"\']*["\'][^>]*>(.*?)</(?:div|section|article|main)>',
    r'(?is)<(?:div|section|article|main)\b[^>]*class=["\'][^"\']*post[^"\']*["\'][^>]*>(.*?)</(?:div|section|article|main)>',
    r"(?is)<main\b[^>]*>(.*?)</main>",
)


def _news_body_candidates(html_text):
    """依常見文章容器抽取候選正文；找不到時回退整頁供段落清洗。"""
    candidates = []
    for pattern in _NEWS_BODY_PATTERNS:
        try:
            matches = re.findall(pattern, html_text or "")
        except re.error:
            continue
        for match in matches:
            if isinstance(match, tuple):
                match = next((part for part in match if part), "")
            if match and match not in candidates:
                candidates.append(match)
    return candidates or [html_text or ""]


_NEWS_PARAGRAPH_BANS = (
    "延伸閱讀",
    "這篇文章最早發佈於",
    "版權所有",
    "All rights reserved",
    "追蹤動區",
    "加入動區",
    "TG 頻道",
    "Line 社群",
)


def _html_to_text(raw):
    """將 HTML 片段轉為純文字，供新聞正文備援擷取使用。"""
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw or "")
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _paragraphs_from_html(container):
    paragraphs = []
    for p_html in re.findall(r"(?is)<p[^>]*>(.*?)</p>", container):
        clean_p = re.sub(r"(?is)<[^>]+>", "", p_html)
        clean_p = html.unescape(clean_p).strip()
        if len(clean_p) < 15:
            continue
        if any(banned in clean_p for banned in _NEWS_PARAGRAPH_BANS):
            continue
        paragraphs.append(clean_p)
    return paragraphs


def _rss_embedded_full_text(entry):
    """優先讀取 RSS content:encoded / Atom content，避免已有全文卻又重抓網頁。"""
    content_items = entry.get("content") or []
    candidates = []
    for item in content_items:
        if isinstance(item, dict):
            value = item.get("value") or item.get("content") or ""
        else:
            value = str(item or "")
        text = _html_to_text(str(value))
        if len(text) > len(candidates):
            candidates = text
    return candidates


def rss_content_length(entry):
    """計算 RSS 摘要／內嵌正文／已擷取全文中最長的可用文字長度。"""
    if not isinstance(entry, dict):
        return 0
    candidates = [
        str(entry.get("full_text") or ""),
        str(entry.get("summary") or ""),
        str(entry.get("description") or ""),
        _rss_embedded_full_text(entry),
    ]
    return max((len(_html_to_text(value)) for value in candidates), default=0)

def _extract_structured_article_text(html_text):
    """從 JSON-LD Article/NewsArticle 的 articleBody 取回來源提供的正文。"""
    candidates = []
    scripts = re.findall(
        r'(?is)<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html_text or "",
    )

    def visit(value):
        if isinstance(value, dict):
            article_body = value.get("articleBody")
            if isinstance(article_body, str):
                clean = _html_to_text(article_body)
                if clean:
                    candidates.append(clean)
            graph = value.get("@graph")
            if graph is not None:
                visit(graph)
            for key in ("mainEntity", "mainEntityOfPage", "hasPart"):
                if key in value:
                    visit(value[key])
        elif isinstance(value, list):
            for item in value:
                visit(item)

    for raw in scripts:
        try:
            visit(json.loads(html.unescape(raw)))
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
    return max(candidates, key=len, default="")


def _extract_meta_descriptions(html_text):
    """擷取 Open Graph、Twitter Card 與一般 description，作為正文備援。"""
    candidates = []
    for tag in re.findall(r"(?is)<meta\b[^>]*>", html_text or ""):
        attributes = {
            key.lower(): html.unescape(value)
            for key, value in re.findall(
                r"""([:\w-]+)\s*=\s*["']([^"']*)["']""", tag
            )
        }
        key = str(attributes.get("property") or attributes.get("name") or "").lower()
        if key in ("og:description", "twitter:description", "description"):
            value = _html_to_text(attributes.get("content") or "")
            if len(value) >= 40:
                candidates.append(value)
    return max(candidates, key=len, default="")


def _fetch_news_full_text(entry, headers, timeout=10):
    """下載單篇新聞，依 JSON-LD、文章容器與 meta description 擷取可用正文。"""
    url = entry.get("link") or entry.get("url") or ""
    if not url:
        return ""
    try:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_bytes = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            html_text = raw_bytes.decode(charset, errors="replace")
    except Exception as error:
        print(f"[News FullText] 抓取略過 ({url[:45]}...): {error}")
        return ""

    candidates = [
        _extract_structured_article_text(html_text),
        _extract_meta_descriptions(html_text),
    ]
    html_cleaned = re.sub(
        r"(?is)<(script|style|noscript|header|footer|nav|aside|form)[^>]*>.*?</\1>",
        " ",
        html_text,
    )
    for container in _news_body_candidates(html_cleaned):
        paragraphs = _paragraphs_from_html(container)
        candidate = "\n".join(paragraphs).strip()
        if len(candidate) < 150:
            candidate = _html_to_text(container)
        candidate = re.sub(r"\s+", " ", candidate).strip()
        if candidate:
            candidates.append(candidate)
    full_text = max(candidates, key=len, default="")
    return re.sub(r"\s+", " ", full_text).strip()[:5000]


def _enrich_news_entry(index, item, headers):
    entry = item[1] if isinstance(item, tuple) and len(item) == 2 else item
    if not isinstance(entry, dict):
        return index, item, "invalid entry"
    # A short RSS summary is not a full article. Only skip the page fetch when
    # an actual full_text field or embedded content is substantively long.
    existing_full_text = _html_to_text(str(entry.get("full_text") or ""))
    if len(existing_full_text) >= 600:
        return index, item, f"existing full text {len(existing_full_text)} chars"
    embedded_text = _rss_embedded_full_text(entry)
    if len(embedded_text) >= 600:
        entry["full_text"] = embedded_text[:5000]
        return index, item, f"embedded RSS article {min(len(embedded_text), 5000)} chars"
    full_text = _fetch_news_full_text(entry, headers)
    if len(full_text) >= 120:
        entry["full_text"] = full_text[:5000]
        return index, item, f"fetched article {len(entry['full_text'])} chars"
    return index, item, (
        f"short source extract ({len(full_text)} chars); retained summary separately"
    )


def enrich_top_news_with_full_text(news_list, max_articles=4, max_workers=5):
    """並行補抓候選新聞正文；RSS 已有足夠摘要者不重複發送網路請求。"""
    if not news_list:
        return news_list
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    count = min(len(news_list), max(0, int(max_articles)))
    if count <= 0:
        return news_list
    with ThreadPoolExecutor(max_workers=min(max(1, int(max_workers)), count)) as executor:
        results = list(executor.map(
            lambda pair: _enrich_news_entry(pair[0], pair[1], headers),
            enumerate(news_list[:count]),
        ))
    for index, item, status in results:
        entry = item[1] if isinstance(item, tuple) and len(item) == 2 else item
        title = str(entry.get("title") or "")[:30] if isinstance(entry, dict) else ""
        print(f"[News FullText] 第 {index + 1} 則：{status}｜{title}")
    return news_list


def prioritize_content_rich_news(news_list, min_chars=120):
    """穩定排序：有足夠來源正文的新聞優先，同品質層內維持原始新鮮度順序。"""
    def has_substantive_text(item):
        entry = item[1] if isinstance(item, tuple) and len(item) == 2 else item
        return isinstance(entry, dict) and rss_content_length(entry) >= int(min_chars)

    return sorted(news_list or [], key=lambda item: not has_substantive_text(item))


# ── 恐慌與貪婪指數 ──────────────────────────────────────────

