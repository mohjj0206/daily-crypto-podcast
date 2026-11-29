"""Pure helpers for the legacy single-coin special-topic pipeline.

This module deliberately has no network, media, AI, or YouTube dependencies so
its selection and indicator helpers can be tested without running production.
"""

import calendar
import re


SUPPORTED_COINS = {
    "BTC": {
        "name": "比特幣",
        "english": "Bitcoin",
        "aliases": ("BTC", "Bitcoin", "比特幣"),
        "coingecko_id": "bitcoin",
        "color": "#f59e0b",
    },
    "ETH": {
        "name": "以太幣",
        "english": "Ethereum",
        "aliases": ("ETH", "Ethereum", "以太幣", "以太坊"),
        "coingecko_id": "ethereum",
        "color": "#818cf8",
    },
    "SOL": {
        "name": "Solana",
        "english": "Solana",
        "aliases": ("SOL", "Solana", "索拉納"),
        "coingecko_id": "solana",
        "color": "#34d399",
    },
    "XRP": {
        "name": "瑞波幣",
        "english": "XRP",
        "aliases": ("XRP", "Ripple", "瑞波幣"),
        "coingecko_id": "ripple",
        "color": "#38bdf8",
    },
    "ADA": {
        "name": "艾達幣",
        "english": "Cardano",
        "aliases": ("ADA", "Cardano", "艾達幣"),
        "coingecko_id": "cardano",
        "color": "#60a5fa",
    },
    "ZEC": {
        "name": "Zcash",
        "english": "Zcash",
        "aliases": ("ZEC", "Zcash", "大零幣"),
        "coingecko_id": "zcash",
        "color": "#fbbf24",
    },
}


def entry_timestamp(entry):
    """Return the Unix timestamp from an RSS entry, or zero when unavailable."""
    published = entry.get("published_parsed") or entry.get("updated_parsed")
    return calendar.timegm(published) if published else 0


def coin_alias_matches(text, alias):
    """Match ticker symbols as whole tokens and names case-insensitively."""
    if alias.isascii() and alias.isupper():
        return re.search(
            rf"(?<![A-Z0-9]){re.escape(alias)}(?![A-Z0-9])", text, re.I
        ) is not None
    return alias.casefold() in text.casefold()


def coin_match_score(article, coin_code):
    """Weight a coin mention in an article title more heavily than its summary."""
    metadata = SUPPORTED_COINS[coin_code]
    title = article["title"]
    summary = article["summary"]
    title_matches = sum(
        coin_alias_matches(title, alias) for alias in metadata["aliases"]
    )
    summary_matches = sum(
        coin_alias_matches(summary, alias) for alias in metadata["aliases"]
    )
    return title_matches * 5 + summary_matches


def deduplicate_articles(articles):
    """Keep the newest article for each URL (or normalized title when URL is absent)."""
    seen = set()
    unique = []
    for article in sorted(
        articles, key=lambda item: item["published"], reverse=True
    ):
        key = article["link"] or article["title"].casefold()
        if key in seen:
            continue
        seen.add(key)
        unique.append(article)
    return unique


def calc_sma(values, period):
    """Calculate a simple moving average for the latest period."""
    if len(values) < period:
        return None
    return sum(values[-period:]) / period


def calc_rsi(values, period=14):
    """Calculate the legacy special-topic RSI using the latest period changes."""
    if len(values) <= period:
        return None
    changes = [
        values[index] - values[index - 1]
        for index in range(len(values) - period, len(values))
    ]
    gains = sum(max(change, 0) for change in changes) / period
    losses = sum(max(-change, 0) for change in changes) / period
    if losses == 0:
        return 100.0 if gains else 50.0
    return 100 - 100 / (1 + gains / losses)


def select_coin(target_coin, recent_news):
    """Select an explicitly requested coin or the strongest recent-news match."""
    requested = (target_coin or "AUTO").strip().upper()
    if requested not in ("", "AUTO") and requested not in SUPPORTED_COINS:
        raise ValueError(
            f"TARGET_COIN 必須是 AUTO 或 {', '.join(SUPPORTED_COINS)}，收到：{requested}"
        )
    if requested in SUPPORTED_COINS:
        return requested
    if not recent_news:
        raise RuntimeError("近 48 小時沒有可用的幣種新聞，無法自動選題。")

    candidates = []
    for article in recent_news:
        for coin_code in SUPPORTED_COINS:
            score = coin_match_score(article, coin_code)
            if score:
                freshness = article["published"] / 1_000_000_000
                candidates.append((score, freshness, coin_code))
    if not candidates:
        raise RuntimeError("近 48 小時新聞未提及支援的主流幣，無法自動選題。")
    _, _, coin_code = max(candidates, key=lambda item: (item[0], item[1]))
    return coin_code


def search_feed_url(base_url, query):
    """Build a WordPress RSS search URL."""
    from urllib.parse import urlencode

    parameters = urlencode({"s": query, "feed": "rss2"})
    return f"{base_url}/?{parameters}"


def select_trigger_article(coin_code, recent_news, context_articles):
    """Choose the strongest recent article, then a context article, or a safe fallback."""
    matches = [
        article for article in recent_news
        if coin_match_score(article, coin_code)
    ]
    if matches:
        return max(
            matches,
            key=lambda article: (
                coin_match_score(article, coin_code),
                article["published"],
            ),
        )
    if context_articles:
        return context_articles[0]
    return {
        "title": f"{SUPPORTED_COINS[coin_code]['name']}市場與生態發展觀察",
        "summary": "近 48 小時沒有找到符合條件的單一幣種新聞，專題將以可查證的行情與生態資料作為導火線。",
        "link": "",
        "published": 0,
        "source": "",
    }


def article_context(articles):
    """Format selected articles as source-grounded context for script generation."""
    if not articles:
        return "目前沒有取得可用的相關報導，請明確指出資料限制，不要虛構新聞或事件。"
    return "\n\n".join(
        f"{index}. {article['title']}\n摘要：{article['summary'] or '無摘要'}"
        for index, article in enumerate(articles, 1)
    )
