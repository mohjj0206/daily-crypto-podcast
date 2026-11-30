"""Narration-aware B-roll search planning and metadata relevance.

The search provider needs short, concrete visual phrases.  OpenCLIP remains the
final visual gate; metadata relevance is a recall-oriented pre-filter only.
"""
import re

_ASSET_ALIASES = {
    "bitcoin": {"bitcoin", "btc"},
    "ethereum": {"ethereum", "ether", "eth"},
    "solana": {"solana", "sol"},
    "xrp": {"xrp", "ripple"},
    "cardano": {"cardano", "ada"},
    "zcash": {"zcash", "zec"},
}

# A concept is a visual scene, not a literal keyword.  These aliases deliberately
# allow stock footage to illustrate the scene without falsely requiring a coin ticker.
_SCENE_ALIASES = {
    "trading": {"trading", "trade", "trader", "traders", "exchange", "orderbook", "ticker", "tradingfloor"},
    "chart": {"chart", "charts", "graph", "graphs", "candlestick", "pricechart", "marketdata"},
    "central_bank": {"central", "bank", "federalreserve", "fed", "boj", "bankofjapan", "centralbank"},
    "rates": {"interest", "rate", "rates", "monetary", "policy", "meeting"},
    "computer": {"computer", "monitor", "monitors", "screen", "screens", "terminal", "keyboard"},
    "people": {"person", "people", "crowd", "office", "professional", "analyst", "investor", "advisor"},
    "security": {"security", "cybersecurity", "cyber", "hacker", "hacking", "phishing", "malware", "breach"},
    "server": {"server", "servers", "datacenter", "datacentre", "rack", "racks", "infrastructure"},
    "mining": {"mining", "miner", "miners", "rig", "hardware", "hashrate"},
    "blockchain": {"blockchain", "ledger", "network", "node", "nodes", "decentralized", "distributed"},
    "wallet": {"wallet", "address", "custody", "key", "keys", "vault"},
    "payment": {"payment", "payments", "fintech", "transfer", "transaction", "transactions", "checkout"},
    "portfolio": {"portfolio", "allocation", "investment", "investments", "planning", "wealth"},
    "sentiment": {"sentiment", "emotion", "fear", "greed", "panic", "confidence", "psychology"},
    "volatility": {"volatility", "volatile", "crash", "selloff", "rally", "surge", "decline", "downtrend", "uptrend"},
    "money": {"money", "cash", "currency", "banknotes", "dollar", "dollars", "coins"},
    "city": {"city", "building", "buildings", "skyline", "district", "architecture"},
    "industrial": {"factory", "industrial", "facility", "plant", "warehouse", "production"},
    "data": {"data", "analytics", "digital", "visualization", "dashboard", "statistics"},
}

_STOP = {
    "the", "and", "for", "with", "from", "into", "over", "under", "about", "of", "in", "at", "by", "to", "on",
    "this", "that", "these", "those", "history", "index", "extreme", "shadow",
    "strategic", "disciplined", "long", "short", "position", "psychology",
    "matrix", "rule", "rules", "checklist", "hike", "rise", "rising",
    "fall", "falling", "today", "latest", "crypto", "cryptocurrency",
}

# Ordered by editorial specificity.  Keep queries compact so Pixabay does not
# match an arbitrary noun buried in a long narration sentence.
_SEARCH_RULES = (
    (("fear", "greed", "sentiment", "panic", "retail", "leverage", "liquidation", "情緒", "恐慌", "貪婪", "散戶", "槓桿"),
     ("trader emotion", "stock market trading screen", "financial market chart", "trading floor")),
    (("central", "bank", "boj", "japan", "fed", "federal", "interest", "rate", "rates", "macro", "央行", "利率", "升息", "降息", "日本銀行"),
     ("central bank building", "central bank meeting", "interest rate decision", "financial district")),
    (("allocation", "portfolio", "investment", "dca", "asset", "資產配置", "投資組合", "定期定額"),
     ("investment portfolio", "financial planning", "financial advisor meeting", "investment chart")),
    (("hack", "hacker", "security", "phishing", "scam", "wallet", "資安", "駭客", "詐騙", "釣魚", "錢包"),
     ("cybersecurity", "computer security", "server room", "digital wallet")),
    (("mining", "miner", "hashrate", "礦工", "挖礦", "算力", "礦場"),
     ("bitcoin mining rigs", "server facility", "industrial computer hardware")),
    (("stablecoin", "payment", "settlement", "usdt", "usdc", "穩定幣", "支付", "清算"),
     ("digital payment", "fintech payment", "financial transaction")),
    (("blockchain", "onchain", "on-chain", "whale", "transaction", "transfer", "鏈上", "巨鯨", "轉帳", "區塊鏈"),
     ("blockchain network", "digital data network", "computer server", "financial transaction")),
    (("chart", "price", "market", "trading", "bull", "bear", "rally", "crash", "下跌", "上漲", "走勢", "價格", "圖表"),
     ("financial market chart", "trading desk monitors", "stock market ticker", "trader computer monitors")),
    (("news", "event", "story", "事件", "新聞", "案例"),
     ("financial news studio", "business newsroom", "trading floor", "financial district")),
)


def _tokens(value):
    text = str(value or "").lower().replace("_", " ").replace("-", " ")
    return set(re.findall(r"[a-z0-9]+", text))


def _normalize_query(value):
    text = re.sub(r"[^a-zA-Z0-9 ]+", " ", str(value or "").lower())
    words = [word for word in text.split() if word not in _STOP and not word.isdigit()]
    # Keep short ticker symbols; remove only obvious filler and cap the provider query.
    return " ".join(words[:5]).strip()


def build_search_queries(keywords, max_queries=8):
    """Turn long or abstract storyboard text into short Pixabay-friendly queries.

    All explicit short queries are preserved before generated alternatives. This
    prevents expansion of the first topic from crowding out later specific topics.
    """
    if not keywords:
        return []
    raw_values = (
        [part.strip() for part in re.split(r"[,，;；\n]+", keywords) if part.strip()]
        if isinstance(keywords, str)
        else [str(item).strip() for item in keywords if str(item).strip()]
    )
    output = []
    expansions = []
    deferred = []

    def add(target, value):
        value = re.sub(r"\s+", " ", str(value or "")).strip()
        if not value or re.search(r"[\u3400-\u9fff\uf900-\ufaff]", value):
            return
        key = value.lower()
        if key not in {item.lower() for item in target} and len(target) < max_queries:
            target.append(value)

    for raw in raw_values:
        words = _tokens(raw)
        compact = _normalize_query(raw)
        if len(words) <= 5:
            add(output, compact or raw)
        else:
            deferred.append(compact or raw)

        matched = []
        raw_lower = raw.lower()
        raw_tokens = _tokens(raw)
        for terms, phrases in _SEARCH_RULES:
            rule_matches = any(
                (term in raw_lower) if re.search(r"[\u3400-\u9fff\uf900-\ufaff]", term)
                else bool(_tokens(term) & raw_tokens)
                for term in terms
            )
            if rule_matches:
                matched.extend(phrases)
        expansions.extend(matched)

        # Keep entity-specific search as a late, optional precision attempt.
        for entity, aliases in _ASSET_ALIASES.items():
            if words & aliases:
                scene = next((p for p in matched if p), "")
                if scene and entity not in scene.lower():
                    expansions.append(f"{entity} {scene}")
                break

    for phrase in expansions:
        add(output, phrase)
    for raw in deferred:
        add(output, raw)
    return output[:max_queries]


def _scene_concepts(words):
    compact = {word.replace("_", "") for word in words}
    concepts = set()
    for concept, aliases in _SCENE_ALIASES.items():
        aliases_compact = {item.replace("_", "") for item in aliases}
        if compact & aliases_compact:
            concepts.add(concept)
    return concepts


def score_metadata_relevance(hit, query):
    """Score title/tags against visual scene concepts; crypto entity is a bonus.

    A ticker mismatch is not an automatic rejection: generic but relevant footage
    (traders, charts, central banks, server rooms) can illustrate a crypto story.
    OpenCLIP still decides whether the actual frames are relevant.
    """
    hit = hit or {}
    query_words = _tokens(query)
    hit_words = _tokens(f"{hit.get('title') or ''} {hit.get('tags') or ''}")
    query_assets = {
        name for name, aliases in _ASSET_ALIASES.items() if query_words & aliases
    }
    hit_assets = {
        name for name, aliases in _ASSET_ALIASES.items() if hit_words & aliases
    }
    query_scenes = _scene_concepts(query_words)
    hit_scenes = _scene_concepts(hit_words)
    matched_scenes = sorted(query_scenes & hit_scenes)
    matched_tokens = sorted(query_words & hit_words)
    bearish_terms = {"bear", "bearish", "downtrend", "decline", "declining", "selloff", "crash"}
    bullish_terms = {"bull", "bullish", "uptrend", "rally", "surge", "breakout"}
    query_bearish = bool(query_words & bearish_terms)
    query_bullish = bool(query_words & bullish_terms)
    hit_bearish = bool(hit_words & bearish_terms)
    hit_bullish = bool(hit_words & bullish_terms)
    direction_mismatch = (
        (query_bearish and hit_bullish and not hit_bearish)
        or (query_bullish and hit_bearish and not hit_bullish)
    )

    if direction_mismatch:
        accepted = False
        coverage = 0.0
        reason = "direction_mismatch"
    elif query_scenes:
        accepted = bool(matched_scenes)
        coverage = len(matched_scenes) / max(1, len(query_scenes))
        reason = "scene_concept_match" if accepted else "no_matching_scene_concept"
    elif query_assets:
        # An entity-only query is too vague to establish a useful B-roll scene.
        accepted = False
        coverage = 0.0
        reason = "missing_scene_concept"
    else:
        meaningful = query_words - _STOP
        overlap = meaningful & hit_words
        coverage = len(overlap) / max(1, len(meaningful))
        accepted = bool(overlap)
        reason = "keyword_match" if accepted else "no_metadata_overlap"

    entity_match = bool(query_assets & hit_assets)
    score = min(1.0, coverage * 0.85 + (0.15 if entity_match else 0.0))
    return {
        "accepted": accepted,
        "score": round(score, 3),
        "matched": sorted(set(matched_tokens) | set(matched_scenes)),
        "matched_concepts": matched_scenes,
        "query_concepts": sorted(query_scenes),
        "entity_match": entity_match,
        "reason": reason,
    }
