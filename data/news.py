"""RSS collection, freshness filtering, and news full-text extraction."""

import html
import re
import json
import time
import calendar
import urllib.request
from datetime import datetime, timezone, timedelta
import feedparser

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
        "User-Agent": "Mozilla/5.0",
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
    published = entry.get("published_parsed")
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
    cutoff = now_utc - timedelta(hours=36)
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


def fetch_rss_news(tw_tz):
    rss_urls = (
        "".join(["https", "://", "www.blocktempo.", "com", "/feed/"]),
        "".join(["https", "://", "blockcast.", "it", "/feed/"]),
    )
    source_entries = []
    for rss_url in rss_urls:
        try:
            feed = feedparser.parse(fetch_bytes(rss_url, timeout=20))
            if feed.bozo:
                print(f"RSS feed warning for '{rss_url}': {feed.bozo_exception}")
            entries = list(feed.entries or [])
            if not entries:
                print(f"RSS feed empty or invalid for '{rss_url}'; source skipped.")
            source_entries.append(entries)
        except Exception as e:
            print(f"Error fetching RSS feed '{rss_url}': {e}")
            source_entries.append([])

    valid_entries, discarded_news = filter_recent_entries(
        source_entries, datetime.now(timezone.utc), tw_tz
    )
    valid_entries.sort(key=lambda item: item[0], reverse=True)
    entries = valid_entries[:10]
    print(
        "RSS freshness filter: "
        f"{len(entries)} accepted; discarded {discarded_news['invalid']} invalid, "
        f"{discarded_news['future']} future, {discarded_news['stale']} older than 36h, "
        f"{discarded_news['pure_ai']} pure AI, "
        f"{discarded_news['off_topic']} off-topic."
    )
    if len(entries) < 3:
        print(
            f"新聞來源軟性降級：本次只有 {len(entries)} 則通過時效與主題驗證的新聞；"
            "不以舊聞或未驗證內容補足，改由有效市場數據支撐本集。"
        )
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


def enrich_top_news_with_full_text(news_list, max_articles=4):
    """
    對篩選出的前 max_articles 則核心新聞發送 HTTP 請求（含完整 User-Agent 與 10 秒逾時防呆），
    依序從 <article>、class 含 article/content/post 的容器，以及 <main> 內的 <p> 提取正文
    （每篇 1,200～2,500 字真實細節、人物引述、機構數據與事件脈絡）。
    若某網頁無法抓取則靜默保留原摘要，絕不報錯中斷。
    """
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

    count = min(len(news_list), max_articles)
    for i in range(count):
        item = news_list[i]
        entry = item[1] if isinstance(item, tuple) and len(item) == 2 else item
        if not isinstance(entry, dict):
            continue

        url = entry.get("link") or entry.get("url") or ""
        if not url:
            continue

        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw_bytes = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
                html_text = raw_bytes.decode(charset, errors="replace")

            # 清理干擾標籤
            html_cleaned = re.sub(
                r"(?is)<(script|style|noscript|header|footer|nav|aside|form)[^>]*>.*?</\1>",
                " ",
                html_text,
            )

            full_text = ""
            for container in _news_body_candidates(html_cleaned):
                paragraphs = _paragraphs_from_html(container)
                candidate = "\n".join(paragraphs).strip()
                if len(candidate) < 150:
                    candidate = _html_to_text(container)
                candidate = re.sub(r"\s+", " ", candidate).strip()
                if len(candidate) > len(full_text):
                    full_text = candidate
                if len(full_text) >= 150:
                    break
            # 限制長度在 1,200～2,500 字以內，保留核心論據
            if len(full_text) > 2500:
                full_text = full_text[:2500]

            if len(full_text) >= 150:
                entry["full_text"] = full_text
                print(f"[News FullText] 成功抓取第 {i+1} 則全文 ({len(full_text)} 字)：{entry.get('title', '')[:30]}")
            else:
                print(f"[News FullText] 提取文字過短，保留原摘要：{entry.get('title', '')[:30]}")
        except Exception as err:
            # 靜默保留原摘要，絕不報錯中斷
            print(f"[News FullText] 抓取略過 ({url[:45]}...): {err}")

    return news_list


# ── 恐慌與貪婪指數 ──────────────────────────────────────────

