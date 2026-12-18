"""Narration-aware B-roll search planning and metadata relevance.

The search provider needs short, concrete visual phrases.  The asset editor's
keyword rule (score_editor_keyword_match) decides metadata acceptance, and
OpenCLIP is the visual gate at the single pipeline threshold 0.22 (see
media/broll_visual_relevance.py): a clip must pass both to reach the film.
"""
import re

_ASSET_ALIASES = {
    "bitcoin": {"bitcoin", "btc"},
    "ethereum": {"ethereum", "ether", "eth"},
    "solana": {"solana", "sol"},
    "xrp": {"xrp", "ripple"},
    "cardano": {"cardano", "ada"},
    "zcash": {"zcash", "zec"},
    # Treat stablecoins as a distinct asset class: a generic "payment" tag alone
    # must not make arbitrary cash footage a strong match for USDT/USDC scenes.
    "stablecoin": {"stablecoin", "stablecoins", "usdt", "usdc", "usde", "usds", "dai", "tether"},
}

# A concept is a visual scene, not a literal keyword.  These aliases deliberately
# allow stock footage to illustrate the scene without falsely requiring a coin ticker.
_SCENE_ALIASES = {
    "trading": {"trading", "trade", "trader", "traders", "exchange", "orderbook", "ticker", "tradingfloor"},
    "chart": {"chart", "charts", "graph", "graphs", "candlestick", "pricechart", "marketdata"},
    "central_bank": {"central", "bank", "federalreserve", "fed", "boj", "bankofjapan", "centralbank"},
    "rates": {"interest", "rate", "rates", "monetary", "policy", "meeting"},
    "computer": {"computer", "monitor", "monitors", "screen", "screens", "terminal", "keyboard", "smartphone", "mobile", "tablet"},
    "people": {"person", "people", "crowd", "office", "professional", "analyst", "investor", "advisor"},
    "security": {"security", "cybersecurity", "cyber", "hacker", "hacking", "phishing", "malware", "breach"},
    "server": {"server", "servers", "datacenter", "datacentre", "rack", "racks", "infrastructure"},
    # "hardware" is deliberately NOT a mining alias: bare "hardware" matches
    # any computer hardware (CPU / motherboard / keyboard), so a "hardware
    # wallet" query used to accept mining-adjacent hardware footage through
    # the mining concept alone (run 49093969374 seg8: 32443 / 1048 / 47219).
    "mining": {"mining", "miner", "miners", "rig", "hashrate"},
    "blockchain": {"blockchain", "ledger", "network", "node", "nodes", "decentralized", "distributed"},
    # "key" / "keys" are deliberately NOT wallet aliases: a keyboard clip's
    # "key, keycap" tags used to match the wallet concept, so "hardware wallet
    # close up" accepted a computer keyboard (run 49093969374 seg8: 1048).
    # Genuine key footage is tagged "wallet" / "crypto" / "security" as well.
    "wallet": {"wallet", "address", "custody", "vault"},
    "payment": {"payment", "payments", "fintech", "transfer", "transaction", "transactions", "checkout"},
    "stablecoin": {"stablecoin", "stablecoins", "usdt", "usdc", "usde", "usds", "dai", "tether"},
    "portfolio": {"portfolio", "allocation", "investment", "investments", "planning", "wealth"},
    "sentiment": {"sentiment", "emotion", "fear", "greed", "panic", "confidence", "psychology"},
    "volatility": {"volatility", "volatile", "crash", "selloff", "rally", "surge", "decline", "downtrend", "uptrend"},
    "money": {"money", "cash", "currency", "banknotes", "dollar", "dollars", "coins"},
    "city": {"city", "building", "buildings", "skyline", "district", "architecture"},
    "industrial": {"factory", "industrial", "facility", "plant", "warehouse", "production"},
    "data": {"data", "analytics", "digital", "visualization", "dashboard", "statistics"},
    "corporate_finance": {"corporate", "company", "companies", "business", "businesses", "finance", "financial", "documents", "document", "filing", "report", "reports", "balance", "sheet", "accounting", "statement", "statements"},
    "debt_collateral": {"debt", "bond", "bonds", "loan", "loans", "lending", "credit", "collateral", "pledge", "pledged", "repayment", "refinance", "refinancing", "treasury"},
    "liquidity": {"liquidity", "cashflow", "cash", "capital", "funding", "outflow", "inflow", "withdrawal", "reserve", "reserves", "buffer"},
    "funds_etf": {"etf", "fund", "funds", "assetmanager", "institutional", "institution", "custody", "shares", "equity", "equities"},
    "energy": {"energy", "power", "electricity", "fusion", "nuclear", "renewable", "solar", "grid"},
    "legal_regulatory": {"regulation", "regulatory", "sec", "filing", "court", "lawsuit", "compliance", "government", "policy"},
    "merger": {"merger", "acquisition", "acquire", "deal", "partnership", "contract", "negotiation"},
    # 半導體實體場景：台積電段曾因無此規則落到泛用搜尋配出磚牆
    # （2026-12-17 日報缺陷），晶圓/無塵室才是對應畫面。
    "semiconductor": {"semiconductor", "semiconductors", "wafer", "wafers", "chip", "chips", "fab", "cleanroom", "tsmc", "microchip", "circuit"},
}

# Curated scene-specific alternatives are appended only after the authored query.
# They improve recall without falling back to generic trading floors/server rooms.
_EXPLICIT_SCENE_ALTERNATIVES = (
    ({"stablecoin", "usdt", "usdc", "tether", "payment", "settlement", "支付", "穩定幣"},
     ("digital payment terminal", "mobile wallet payment", "blockchain settlement")),
    ({"cross", "border", "remittance", "匯款", "跨境"},
     ("cross border remittance", "international money transfer")),
    ({"exchange", "order", "book", "orderbook", "交易所"},
     ("cryptocurrency exchange trading screen", "order book trading monitor")),
    ({"layer", "rollup", "arbitrum", "base", "optimism", "擴容", "二層"},
     ("layer two blockchain network", "rollup transaction dashboard")),
    ({"issuer", "reserve", "audit", "redemption", "compliance", "儲備", "凍結"},
     ("stablecoin reserve audit", "financial compliance office")),
    ({"fee", "staking", "validator", "gas", "burn", "費用", "質押", "驗證者"},
     ("blockchain validator staking", "network transaction fees")),
)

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
    (("tsmc", "semiconductor", "wafer", "chip", "台積電", "半導體", "晶片", "晶圓", "先進製程"),
     ("semiconductor wafer cleanroom", "computer chip circuit close up", "semiconductor factory engineer")),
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
    (("collateral", "pledge", "debt", "bond", "loan", "credit", "repayment", "refinance", "balance sheet", "財報", "債務", "債券", "抵押", "質押", "貸款", "融資"),
     ("corporate finance documents", "business loan agreement", "financial paperwork desk", "bank lending meeting", "corporate treasury office")),
    (("liquidity", "cash flow", "capital flow", "reserve", "funding", "outflow", "inflow", "流動性", "資金流", "現金流", "資金外流"),
     ("cash flow financial analysis", "money transfer banking", "bank vault cash", "financial market liquidity", "business finance meeting")),
    (("etf", "fund", "institutional", "asset manager", "shares", "equity", "基金", "ETF", "機構", "持股"),
     ("investment fund manager", "stock exchange trading floor", "institutional investment office", "financial portfolio management")),
    (("energy", "fusion", "nuclear", "electricity", "power", "能源", "核融合", "電力"),
     ("fusion energy laboratory", "power plant industrial facility", "energy research laboratory", "electricity grid infrastructure")),
    (("merger", "acquisition", "partnership", "deal", "合併", "收購", "併購", "合作"),
     ("corporate merger business meeting", "business negotiation boardroom", "corporate headquarters meeting")),
    (("regulation", "regulatory", "sec", "filing", "compliance", "government", "court", "lawsuit", "監管", "申報", "法規", "訴訟"),
     ("regulatory filing documents", "government financial building", "lawyer reviewing documents", "corporate compliance office")),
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


def build_search_queries(keywords, max_queries=8, *, explicit_scenes=False):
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

    # Reel inputs may also be comma-delimited seed collections. Only callers
    # that explicitly opt in may bypass the legacy taxonomy expansion.
    explicit_scenes = bool(explicit_scenes)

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
        if explicit_scenes:
            # Keep the authored scene precise, but long natural-language queries
            # are often truncated by stock-search providers. Split only that same
            # authored scene into overlapping 5-word windows; never add taxonomy
            # fallbacks such as generic trading floors or server rooms.
            scene_words = [
                word for word in re.sub(r"[^a-zA-Z0-9 ]+", " ", str(raw or "").lower()).split()
                if word not in (_STOP - {"crypto", "cryptocurrency", "screens"}) and not word.isdigit()
            ]
            add(output, " ".join(scene_words[:5]) or compact or raw)
            if len(scene_words) > 5:
                add(deferred, " ".join(scene_words[-5:]))
            if len(scene_words) > 8:
                add(deferred, " ".join(scene_words[2:6]))
            continue
        elif len(words) <= 5:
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

    if explicit_scenes:
        # Preserve every authored query window first. Only then add tightly scoped
        # visual alternatives for scenes where stock footage may use different tags.
        for phrase in deferred:
            add(output, phrase)
        for raw in raw_values:
            raw_lower = raw.lower()
            raw_words = _tokens(raw)
            for terms, phrases in _EXPLICIT_SCENE_ALTERNATIVES:
                matched = any(
                    (term in raw_lower)
                    if re.search(r"[\u3400-\u9fff\uf900-\ufaff]", term)
                    else bool(_tokens(term) & raw_words)
                    for term in terms
                )
                if matched:
                    for phrase in phrases:
                        add(output, phrase)
        return output[:max_queries]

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

    meaningful = query_words - _STOP - set().union(*_ASSET_ALIASES.values())
    overlap = meaningful & hit_words
    # Metadata is deliberately a recall-oriented pre-filter. Exact scene aliases
    # are useful, but stock providers often tag footage with ordinary words such
    # as "business", "documents", "cash" or "office" rather than our taxonomy.
    # Accept either a scene-concept match or at least two meaningful topic words;
    # the sampled-frame OpenCLIP check remains the final visual relevance gate.
    # "hardware" / "close" / "up" are framing or modifier words, not topics:
    # an overlap made only of them (e.g. "hardware wallet close up" against
    # "computer hardware, close-up") must not count as a topic match.
    token_threshold = 2 if len(meaningful) >= 2 else 1
    if direction_mismatch:
        accepted = False
        coverage = 0.0
        reason = "direction_mismatch"
    elif matched_scenes:
        accepted = True
        coverage = max(
            len(matched_scenes) / max(1, len(query_scenes)),
            len(overlap) / max(1, len(meaningful)),
        )
        reason = "scene_concept_match"
    elif len(overlap) >= token_threshold:
        coverage = len(overlap) / max(1, len(meaningful))
        if overlap - _GENERIC_MATCH_WORDS:
            accepted = True
            reason = "multi_keyword_match"
        else:
            accepted = False
            reason = "generic_word_overlap_only"
    else:
        accepted = False
        coverage = len(overlap) / max(1, len(meaningful))
        reason = (
            "no_matching_scene_concept" if query_scenes
            else "insufficient_topic_overlap" if query_assets
            else "no_metadata_overlap"
        )

    entity_match = bool(query_assets & hit_assets)
    stablecoin_query = "stablecoin" in query_assets
    stablecoin_context = set(matched_scenes) - {
        "stablecoin", "payment", "money", "corporate_finance", "liquidity",
    }
    stablecoin_context_missing = (
        stablecoin_query and not entity_match and not stablecoin_context
    )
    if stablecoin_context_missing:
        accepted = False
        reason = "stablecoin_context_missing"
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


# 只由修飾／取景詞組成的重疊不算主題匹配（見 score_metadata_relevance）。
_GENERIC_MATCH_WORDS = frozenset({"hardware", "close", "up"})


# ── 素材編輯器同款關鍵字評分 ───────────────────────────────
# 規則逐字對齊 docs/book-deep-dive-editor/index.html 的 dispatchAutoCuration
# （Mini Story 自動補齊）：候選池是整個共用素材庫；haystack 為
# title + tags + search_query + keywords + creator；每個建議詞完整命中 +4、
# 每個 ≥4 字元單詞命中 +1；最高分 ≥2 接受；授權檢查由呼叫端負責。
# 關鍵字評分只決定 metadata 接受與否；CLIP 0.22 視覺門檻由呼叫端
# （broll_engine._editor_keyword_decision）另外把關，兩道都要過。
#
# 複合詞的修飾詞不能單獨計分：例如 "hardware wallet" 裡的 "hardware"
# 沒有 "wallet" 就是一般的電腦硬體（"computer hardware"），不是錢包。
# 修飾詞只有在其中心詞（head）也出現在素材標籤裡時才計分（見
# _COMPOUND_HEAD_WORDS）；整句命中（+4）不受影響，因為整句出現時
# 中心詞必然也在場。
_COMPOUND_HEAD_WORDS = {
    "hardware wallet": "wallet",
    "cold wallet": "wallet",
    "paper wallet": "wallet",
    "digital wallet": "wallet",
    "smart contract": "contract",
    "central bank": "bank",
}
EDITOR_GENERIC_TERMS = frozenset({
    "cryptocurrency industry",
    "digital finance",
    "technology startup",
})
EDITOR_KEYWORD_TERM_POINTS = 4
EDITOR_KEYWORD_WORD_POINTS = 1
EDITOR_KEYWORD_ACCEPT_THRESHOLD = 2
EDITOR_LICENSE_OK = frozenset({
    "commercial_allowed_with_restrictions",
    "original",
})
_EDITOR_WORD_SPLIT = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")


def _editor_terms(terms):
    """Drop the editor's generic fallback terms; they must never score."""
    cleaned = []
    for term in terms or []:
        value = str(term or "").strip().lower()
        if not value or value in EDITOR_GENERIC_TERMS:
            continue
        if value not in cleaned:
            cleaned.append(value)
    return cleaned


def _editor_haystack(asset):
    """The editor's match surface: title/tags/search_query/keywords/creator."""
    asset = asset or {}
    keywords = asset.get("keywords")
    if isinstance(keywords, (list, tuple, set)):
        keywords = " ".join(str(item) for item in keywords)
    # 中英文標籤（Mo 2026-12-18）一併進比對面：中文旁白詞與
    # tags_zh、英文查詢與 tags_en 都能命中，不只靠原始 tags。
    def _joined(value):
        if isinstance(value, (list, tuple, set)):
            return " ".join(str(item) for item in value)
        return str(value or "")
    parts = [
        asset.get("title") or "",
        asset.get("tags") or "",
        asset.get("search_query") or "",
        keywords or "",
        asset.get("creator") or "",
        _joined(asset.get("tags_zh")),
        _joined(asset.get("tags_en")),
        _joined(asset.get("keywords_zh")),
    ]
    return " ".join(str(part) for part in parts).lower()


def score_editor_keyword_match(asset, terms):
    """Score one candidate exactly like the asset editor's auto-curation.

    terms: the scene's suggested keywords (one query string also works: the
    whole phrase scores +4 on substring match and each >=4-char word +1).
    Returns {"score", "accepted", "matched_terms", "matched_words",
    "threshold", "reason"}. License is deliberately NOT checked here; the
    caller enforces EDITOR_LICENSE_OK on records that carry license_status.
    """
    haystack = _editor_haystack(asset)
    active_terms = _editor_terms(terms)
    score = 0
    matched_terms = []
    matched_words = []
    for term in active_terms:
        # 中文詞 2 字即完整語意（礦場/錢包），英文短詞仍排除。
        if (len(term) > 2 or (len(term) == 2 and any(
                "\u4e00" <= ch <= "\u9fff" for ch in term))) \
                and term in haystack:
            score += EDITOR_KEYWORD_TERM_POINTS
            matched_terms.append(term)
        # 複合詞修飾詞：中心詞不在場時，修飾詞不計分（"hardware wallet"
        # 對上 "computer hardware, close-up"：hardware 被擋，只剩 close
        # 的 +1，未達門檻；真正的硬體錢包素材不受影響）。
        blocked_words = set()
        for phrase, head in _COMPOUND_HEAD_WORDS.items():
            if phrase in term and head not in haystack:
                blocked_words.add(phrase.split()[0])
        for word in _EDITOR_WORD_SPLIT.split(term):
            if len(word) >= 4 and word in haystack and word not in blocked_words:
                score += EDITOR_KEYWORD_WORD_POINTS
                if word not in matched_words:
                    matched_words.append(word)
    accepted = score >= EDITOR_KEYWORD_ACCEPT_THRESHOLD
    return {
        "score": score,
        "accepted": accepted,
        "matched_terms": matched_terms,
        "matched_words": sorted(matched_words),
        "threshold": EDITOR_KEYWORD_ACCEPT_THRESHOLD,
        "reason": "editor_keyword_match" if accepted else "editor_keyword_below_threshold",
    }