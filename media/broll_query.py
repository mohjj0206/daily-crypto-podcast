"""Narration-aware B-roll search planning and metadata relevance.

The search provider needs short, concrete visual phrases.  The asset editor's
keyword rule (score_editor_keyword_match) decides acceptance; OpenCLIP is only
a ranking signal and an unrelatedness veto below 0.10, because its typical
score on stock footage (~0.18) sits below the old 0.22 hard gate.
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
    "mining": {"mining", "miner", "miners", "rig", "hardware", "hashrate"},
    "blockchain": {"blockchain", "ledger", "network", "node", "nodes", "decentralized", "distributed"},
    "wallet": {"wallet", "address", "custody", "key", "keys", "vault"},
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
    # 統計／常態分佈（Z-Score）：「curve + monitor」這類詞會被 Pixabay 解讀成
    # 心電圖監測儀，必須補上 bell curve／normal distribution 這種具辨識度
    # 的查詢，否則整幕只剩醫療畫面或交易螢幕。
    ({"bell", "curve", "statistics", "statistic", "deviation", "distribution",
      "normal", "z-score", "zscore", "standard", "標準差", "常態", "鐘形", "統計"},
     ("normal distribution bell curve chart", "statistics data graph")),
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


# P 輪（run 48982929067，O 輪驗收第 2／11 項）：毒查詢與毒素材黑名單。
# O 輪毒素材的精確來源（見 verify-run-48982929067/preview/story_broll_manifest.json
# search_audit）：
# - 裸字查詢 "price"（單詞退回產物）抓到加油站油槍照：Pixabay asset 175
#   （tags 含 "price display, price per gallon"），Shorts 裡持有約 26 秒。
# - 查詢 "bitcoin price chart screen" 抓到旅遊訂房網站：Pixabay asset 29840
#   （"travel, laptop, online booking, flight search ... price comparison"，
#   只因 matched [computer, price, screen] 就被接受）。
# - 查詢 "cryptocurrency price chart" 相關路徑抓到 GME 報價照：
#   pixabay-image:photo:5986888／6882754／6982336 之一（主片 315s 全幅）。
# "price" 在 Pixabay 標籤裡幾乎只出現在商品標價／油價牌／比價網站上，
# 與幣價圖無關；"cryptocurrency price chart" 同理。編輯器評分詞彙
# （EDITOR_KEYWORD_RULES 的「價格」列）保留原詞作評分參考——真正禁的
# 是把它們當成發向 Pixabay 的搜尋查詢，以及選用這些黑名單 asset id。
# sanitize_pixabay_query() 是發向 Pixabay 前的最後一道關卡；本地素材
# 模式（MINI_STORY_LOCAL_MATERIALS_ONLY）下根本不發搜尋，這裡是縱深防禦。
POISON_PIXABAY_PHRASES = ("cryptocurrency price chart",)
POISON_PIXABAY_WORDS = ("price",)
POISON_PIXABAY_REPLACEMENT = "financial market chart"

# O 輪驗收確認的毒素材 Pixabay asset id（照片／影片共用同一 id 空間）：
# 175 加油站油槍、29840 旅遊訂房網站、5986888／6882754／6982336 GME 報價照。
BANNED_PIXABAY_ASSET_IDS = frozenset({"175", "29840", "5986888", "6882754", "6982336"})


def is_banned_pixabay_asset_id(asset_id):
    """True when a Pixabay asset id (or a 'pixabay-image:photo:<id>' /
    'library:<key>' style source id ending in it) is on the P-round denylist."""
    text = str(asset_id or "").strip()
    if not text:
        return False
    if text in BANNED_PIXABAY_ASSET_IDS:
        return True
    for banned in BANNED_PIXABAY_ASSET_IDS:
        if text.endswith(":" + banned):
            return True
    return False


def sanitize_pixabay_query(query):
    """Strip poison phrases/words from an outbound Pixabay query.

    - "cryptocurrency price chart"（整段）→ "financial market chart"。
    - 裸字 "price"（單獨一個詞時）直接丟棄；與其他詞併用時（例如
      "bitcoin price chart screen"）刪掉 price 這個詞，保留其餘實義詞。
    - 清完後無實義詞剩餘時回傳 ""（呼叫端不得發搜尋，改用本地／原生素材）。
    只動查詢字串，不動編輯器評分詞彙表。
    """
    text = re.sub(r"\s+", " ", str(query or "")).strip().lower()
    if not text:
        return ""
    for phrase in POISON_PIXABAY_PHRASES:
        if phrase in text:
            text = text.replace(phrase, POISON_PIXABAY_REPLACEMENT)
    words = [word for word in text.split() if word not in POISON_PIXABAY_WORDS]
    cleaned = " ".join(words).strip()
    if not cleaned:
        return ""
    if cleaned in POISON_PIXABAY_WORDS:
        return ""
    return cleaned


def single_word_fallback_queries(queries, limit=2):
    """Derive single-word Pixabay fallbacks from composite queries.

    run 48917004431: the composite S1 query "thermometer gauge temperature
    measurement" returned 8 Pixabay hits, every one scoring 0-1 against the
    editor terms (each hit matched at most one word; the acceptance threshold
    is 2), so the scene fell back to a static bitcoin photo and the preflight
    rejection then walked into the native remake. A single-word query is
    scored on the word itself (callers pass terms=None for fallback queries),
    so a hit tagged with that word scores term +4 / word +1 = 5 and passes,
    while a hit tagged only with a sibling word ("temperature") still scores
    0. Domain vetoes (medical/grocery/statistics) still apply inside the
    decision, so a forehead-thermometer medical photo stays rejected.
    Only the first `limit` distinct words are returned, in query order, so
    the most topical word ("thermometer") is tried first.
    J-R1 (run 48935236439): bare "gauge" is never returned — it is a poison
    word on Pixabay (Chernobyl control rooms, military dashboards, espresso
    machines all score 0.24-0.29 on it), so "thermometer" stays the first
    fallback and a gauge scene falls back to "temperature"/"measurement"
    instead of re-querying "gauge" alone.
    """
    generic_words = set()
    for phrase in EDITOR_GENERIC_TERMS:
        generic_words.update(
            word for word in _EDITOR_WORD_SPLIT.split(str(phrase).lower())
            if len(word) >= 4
        )
    seen = set()
    words = []
    for query in queries or []:
        for word in _EDITOR_WORD_SPLIT.split(str(query or "").lower()):
            if len(word) < 4 or word in generic_words or word in seen:
                continue
            if word == "gauge":
                continue
            # P 輪：裸字 "price" 是毒詞（O 輪加油站油槍照，Pixabay asset 175，
            # tags "price display, price per gallon"）——與 J-R1 的 "gauge"
            # 同等處理，永遠不當成單詞退回查詢。
            if word == "price":
                continue
            seen.add(word)
            words.append(word)
            if len(words) >= max(0, int(limit or 0)):
                return words
    return words


def reject_vetoed_manifest_assets(manifest, query=""):
    """渲染前攔截 manifest 裡已被 domain 否決清單命中的素材（J-R1）.

    `manifest` 是 story_broll_manifest 類 dict（或含 "items"/"assets"/
    "timeline" 列表的 dict）：掃描每項素材的 title／tags（再加它自己的
    search_query 當場景查詢），命中 domain_mismatch_reason（gauge／
    medical／grocery／statistics 任一）就剔除，並把剔除紀錄寫進 manifest
    的 "rejected_assets"（每筆含 asset_id／title／rejected_reason），不得
    靜默跳過。回傳 (kept_manifest, rejected_list)；傳入的 manifest 不改
    動（回傳淺拷貝）。每項的查詢優先取 item 自身的 search_query／query
    欄位，取不到才用 `query` 參數的場景查詢。
    """
    if isinstance(manifest, dict):
        items = None
        items_key = None
        for key in ("source_assets", "items", "assets", "timeline", "segments"):
            if isinstance(manifest.get(key), list):
                items = manifest[key]
                items_key = key
                break
        if items is None:
            return dict(manifest), []
        kept = dict(manifest)
    elif isinstance(manifest, list):
        items = manifest
        items_key = None
        kept = list(manifest)
    else:
        return manifest, []
    kept_items = []
    rejected = []
    for item in items:
        if not isinstance(item, dict):
            kept_items.append(item)
            continue
        item_query = (
            item.get("search_query") or item.get("query") or query or ""
        )
        reason = domain_mismatch_reason(item, item_query)
        if reason:
            rejected.append({
                "asset_id": item.get("asset_id") or item.get("id") or "",
                "title": str(item.get("title") or ""),
                "rejected_reason": reason,
            })
            continue
        kept_items.append(item)
    if items_key is not None:
        kept[items_key] = kept_items
        prior = list(kept.get("rejected_assets") or [])
        kept["rejected_assets"] = prior + rejected
        return kept, rejected
    return kept_items, rejected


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
        accepted = True
        coverage = len(overlap) / max(1, len(meaningful))
        reason = "multi_keyword_match"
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


# ── 素材編輯器同款關鍵字評分 ───────────────────────────────
# 規則逐字對齊 docs/book-deep-dive-editor/index.html 的 dispatchAutoCuration
# （Mini Story 自動補齊），只有一點不同：haystack 不含 search_query。
# 編輯器裡 search_query 是人工搜尋時輸入的查詢（人工策展訊號）；程式端
# search_query 是當初從 Pixabay 撈到這筆素材用的查詢——把它放進 haystack
# 會讓素材自我認證（「我是被這個查詢找到的，所以我符合這個查詢」）：
# MVRV 一集的心電圖影片就是這樣以 9 分通過（完整詞組 +4 與三個單詞分
# 全來自它自己的 search_query），明明標題／標籤一個查詢詞都沒有。
# 因此程式端 haystack 只用 title + tags + keywords + creator；完整詞組
# +4、每個 ≥4 字元單詞 +1；最高分 ≥2 接受；授權檢查由呼叫端負責。
# 完全不用 CLIP。程式端過去用 OpenCLIP 硬門檻 0.22 當接受條件，但實測
# 影像素材的 CLIP 相似度分佈多半落在門檻之下（MVRV 一集 42 個候選被擋
# 33 個、平均 0.1788），導致半支影片只剩原生底圖；編輯器手動使用時卻
# 能匹配大量素材。改為：關鍵字評分決定接受，CLIP 只排序與極低否決。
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


# 與素材編輯器 docs/book-deep-dive-editor/index.html 的 KEYWORD_RULES 完全
# 相同的中文段落詞彙對照表：suggestedKeywords(text) 用段落文字查表產出建議
# 搜尋詞；程式端過去沒有這層映射，只能拿整句英文查詢當唯一詞彙，導致
# 多字查詢在 Pixabay 逗號分隔的標籤裡幾乎命中不了（MVRV 一集 242 個候選
# 被關鍵字門檻擋掉 220 個）。此表是編輯器規則的一部分，隨編輯器同步更新。
EDITOR_KEYWORD_RULES = (
    ("Coinbase", ("Coinbase", "cryptocurrency exchange", "San Francisco startup")),
    ("Brian Armstrong", ("Brian Armstrong", "Coinbase founder", "tech entrepreneur")),
    ("比特幣", ("Bitcoin", "BTC", "cryptocurrency")),
    ("以太坊", ("Ethereum", "ETH", "smart contract")),
    ("區塊鏈", ("blockchain", "distributed ledger")),
    ("去中心化", ("decentralization", "peer-to-peer network")),
    ("中心化", ("centralized exchange", "custody platform")),
    ("銀行", ("bank", "traditional banking", "bank transfer")),
    ("華爾街", ("Wall Street", "New York Stock Exchange", "institutional finance")),
    ("監管", ("cryptocurrency regulation", "SEC", "government oversight")),
    ("政府", ("US government", "regulatory agency")),
    ("ICO", ("initial coin offering", "token sale")),
    ("代幣", ("crypto token", "token launch")),
    ("泡沫", ("crypto market bubble", "bull market")),
    ("崩跌", ("crypto market crash", "bear market")),
    ("寒冬", ("crypto winter", "bear market")),
    ("駭客", ("crypto hacking", "cybersecurity")),
    ("資安", ("cybersecurity", "data security")),
    ("錢包", ("cryptocurrency wallet", "private key")),
    ("私鑰", ("private key", "hardware wallet")),
    ("交易所", ("cryptocurrency exchange", "trading platform")),
    ("交易平台", ("crypto trading platform", "exchange interface")),
    ("上市", ("Coinbase Nasdaq listing", "stock exchange")),
    ("Nasdaq", ("Nasdaq", "Coinbase direct listing")),
    ("募資", ("venture capital", "startup fundraising")),
    ("投資人", ("venture capital investor", "startup funding")),
    ("新創", ("technology startup", "startup office")),
    ("創業", ("startup founder", "entrepreneurship")),
    ("產品", ("software product", "product development")),
    ("使用者", ("people using smartphone", "mobile app")),
    ("客戶", ("customer support", "financial services")),
    ("信任", ("trust", "financial security")),
    ("風險", ("financial risk", "risk management")),
    ("資產保管", ("crypto custody", "digital asset vault")),
    ("流動性", ("market liquidity", "trading screen")),
    ("價格", ("cryptocurrency price chart", "market data")),
    ("白皮書", ("crypto whitepaper", "technical document")),
    ("程式", ("software code", "computer programming")),
    ("智能合約", ("smart contract", "Ethereum blockchain")),
    ("跨境", ("cross-border payment", "international transfer")),
    ("金融", ("financial services", "global finance")),
    ("矽谷", ("Silicon Valley", "technology campus")),
    ("團隊", ("startup team meeting", "office collaboration")),
    ("內戰", ("corporate conflict", "business meeting")),
    ("破產", ("bankruptcy", "financial distress")),
    ("交易紀錄", ("financial transaction records", "blockchain explorer")),
    ("法遵", ("financial compliance", "KYC identity verification")),
    ("身分驗證", ("identity verification", "KYC")),
    ("客服", ("customer support agent", "call center")),
    ("流量", ("website traffic", "data center servers")),
)


def suggested_editor_keywords(text):
    """與編輯器 suggestedKeywords(text) 完全相同的建議詞產生器。

    段落文字命中任一中文詞就帶入該列英文詞彙，去重；不足 4 個才補三個
    generic 詞，最多回傳 7 個。generic 詞由評分器排除，不參與計分。
    """
    source = str(text or "").lower()
    found = []
    for term, keywords in EDITOR_KEYWORD_RULES:
        if term.lower() in source:
            found.extend(keywords)
    unique = list(dict.fromkeys(found))
    if len(unique) < 4:
        unique.extend([
            "cryptocurrency industry",
            "digital finance",
            "technology startup",
        ])
    return unique[:7]


def _editor_word_hit(word, haystack):
    """單詞命中：完全一致，或僅差一個複數字尾 s（flows/flow、zones/zone）。

    Pixabay 標籤常以單數書寫，查詢詞卻是複數；編輯器的詞彙本身多為單數，
    此寬容只影響程式端查詢詞拆出的單詞，不改變詞組 +4 的精確比對。
    必須是整詞命中：子字串比對會讓查詢詞 market 誤中 supermarket、
    把超市購物車影片配進金融市場場景（一詞多義誤配）。
    """
    tokens = set(re.findall(r"[a-z0-9]+", haystack))
    if word in tokens:
        return True
    if (
        len(word) > 4
        and word.endswith("s")
        and not word.endswith(("ss", "us", "is", "os"))
        and word[:-1] in tokens
    ):
        return True
    if word + "s" in tokens:
        return True
    return False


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
    """程式端比對面：title/tags/keywords/creator，不含 search_query。

    編輯器原規則含 search_query，但那是人工搜尋輸入；程式端儲存的
    search_query 是當初撈到素材用的查詢，放進來會自我認證（見上註解）。
    """
    asset = asset or {}
    keywords = asset.get("keywords")
    if isinstance(keywords, (list, tuple, set)):
        keywords = " ".join(str(item) for item in keywords)
    parts = [
        asset.get("title") or "",
        asset.get("tags") or "",
        keywords or "",
        asset.get("creator") or "",
    ]
    return " ".join(str(part) for part in parts).lower()


# 醫療領域詞彙：心電圖、手術、住院等畫面出現在財經影片永遠是錯配。
# 只有在場景本身不含任何醫療詞時才否決（醫療主題的書／節目不受影響）。
# 2026-12-12 補上疫情詞彙：MVRV Shorts 曾混入 COVID 量體溫影片
#（Pixabay 39136、34579）——coronavirus／covid-19／pandemic 等詞
# 當時不在集合內，且 34579 僅有 medical 一詞、未達兩個詞的否決門檻。
# 注意：thermometer／temperature 不列入——MVRV 以溫度計為比喻，
# 場景查詢本身就是 thermometer，列入會讓否決對溫度計場景失效；
# 醫療量體溫畫面改由片語（temperature screening 等）識別。
MEDICAL_DOMAIN_TERMS = frozenset({
    "ecg", "ekg", "electrocardiogram", "electrocardiograph", "cardiology",
    "cardiac", "cardiologist", "heartbeat", "heart-rhythm", "heart rhythm",
    "hospital", "medical", "healthcare", "clinical", "diagnostics",
    "diagnostic", "patient", "doctor", "nurse", "surgery", "surgical",
    "stethoscope", "x-ray", "xray", "mri", "ultrasound", "ambulance",
    "pharmacy", "vaccine", "vaccination", "disease", "illness", "therapy",
    "treatment", "medicine", "medicinal", "physician", "clinic",
    "coronavirus", "covid", "covid-19", "covid19", "pandemic", "epidemic",
    "virus", "viral", "infection", "fever", "flu", "influenza",
    "quarantine", "symptom", "cough", "sanitizer", "handwashing", "hygiene",
})

# 醫療片語：單看 health／temperature 都太泛，必須是完整片語才算醫療。
MEDICAL_DOMAIN_PHRASES = frozenset({
    "health check", "face mask", "temperature screening",
    "temperature check", "infrared thermometer", "forehead thermometer",
    "health worker", "health screening", "infection control",
})

# 超市／生鮮領域詞彙：supermarket 購物車畫面出現在金融市場場景永遠是
# 「market」一詞多義誤配（Pixabay 47600、47601）。只有在場景本身不含
# 任何超市詞時才否決；真正講超市／零售的節目不受影響。
GROCERY_DOMAIN_TERMS = frozenset({
    "supermarket", "grocery", "hypermarket", "shopping-cart", "checkout",
    "aisle", "cashier", "trolley", "produce", "grocery-store",
    "convenience-store", "shopping-trolley",
})

GROCERY_DOMAIN_PHRASES = frozenset({
    "shopping cart", "grocery store", "store aisle", "supermarket aisle",
    "grocery shopping",
})

# 量表／儀表領域詞彙（J-R1，run 48935236439）：「gauge」這個查詢詞本身
# 就是毒——Pixabay 上 "gauge" 搜回來的頭部結果是車諾比控制室、軍車儀
# 表板、咖啡機、汽車儀表板；CLIP 對 "gauge" 打 0.24–0.29 高分，因為
# 那些畫面確實都是「真 gauge」，現有 medical／grocery／statistics 三類
# 否決攔不住。場景本身不含該領域詞時才否決（真正講核電／咖啡／軍武的
# 節目不受影響）；「dashboard」只在查詢不含汽車主題時否決（汽車主題的
# 節目講儀表板是合理的）。單一強詞即否決（chernobyl 一詞已足夠定性），
# 不像醫療類需兩個詞——核災現場配比特幣週期頂部是完全離題。
GAUGE_DOMAIN_TERMS = frozenset({
    "chernobyl", "nuclear", "reactor", "military", "tank", "espresso",
    "coffee", "dashboard",
})

GAUGE_DOMAIN_PHRASES = frozenset({
    "control room", "power plant", "car dashboard", "nuclear power",
})

# 汽車主題詞：查詢含這些詞時，"dashboard" 不否決（節目本身在講車）。
CAR_THEME_TERMS = frozenset({
    "car", "vehicle", "automobile", "driving", "driver", "auto",
})

# 統計需求詞：場景明確要鐘形曲線／統計圖表時，素材必須帶有統計證據，
# 否則藍色抽象背景（Pixabay 45902、45903）會靠「data」一詞混進來。
# 「data」刻意不在證據詞內——它太泛，抽象背景的標籤裡一定有 data。
STATISTICS_DEMAND_TERMS = frozenset({
    "bell curve", "statistics", "statistical", "standard deviation",
    "histogram", "normal distribution", "gaussian",
})

STATISTICS_EVIDENCE_TERMS = frozenset({
    "bell curve", "histogram", "statistics", "statistical",
    "standard deviation", "normal distribution", "gaussian", "chart",
    "graph", "data visualization", "bar chart", "line chart", "pie chart",
    "scatter plot",
})


def _domain_words(text):
    """領域比對用的詞集合：連字號詞同時保留整詞與拆詞兩種形式。"""
    lowered = str(text or "").lower()
    words = set(re.findall(r"[a-z0-9]+", lowered))
    words |= set(re.findall(r"[a-z0-9][a-z0-9\-]*", lowered))
    return words


def _domain_phrase_hit(text, phrases):
    """片語命中：連字號與空白視為等價。"""
    normalized = re.sub(r"[^a-z0-9]+", " ", str(text or "").lower())
    return any(
        re.sub(r"[^a-z0-9]+", " ", phrase) in normalized for phrase in phrases
    )


def asset_has_medical_domain(asset):
    """標題／標籤是否明顯屬於醫療領域（至少兩個醫療詞，避免誤殺）。"""
    asset = asset or {}
    text = " ".join([
        str(asset.get("title") or ""),
        str(asset.get("tags") or ""),
    ])
    words = _domain_words(text)
    hits = len(words & MEDICAL_DOMAIN_TERMS)
    if _domain_phrase_hit(text, MEDICAL_DOMAIN_PHRASES):
        hits += 2
    return hits >= 2


def query_has_medical_domain(query, terms=None):
    """查詢或編輯器建議詞是否本身就是醫療主題。"""
    texts = [str(query or "")]
    texts.extend(str(term or "") for term in (terms or []))
    joined = " ".join(texts).lower()
    words = set(re.findall(r"[a-z0-9][a-z0-9\-]*", joined))
    return bool(words & MEDICAL_DOMAIN_TERMS)


def asset_has_grocery_domain(asset):
    """標題／標籤是否明顯屬於超市／生鮮領域（至少兩個超市詞，避免誤殺）。"""
    asset = asset or {}
    text = " ".join([
        str(asset.get("title") or ""),
        str(asset.get("tags") or ""),
    ])
    words = _domain_words(text)
    hits = len(words & GROCERY_DOMAIN_TERMS)
    if _domain_phrase_hit(text, GROCERY_DOMAIN_PHRASES):
        hits += 2
    return hits >= 2


def query_has_grocery_domain(query, terms=None):
    """查詢或編輯器建議詞是否本身就是超市／零售主題。"""
    texts = [str(query or "")]
    texts.extend(str(term or "") for term in (terms or []))
    joined = " ".join(texts).lower()
    words = set(re.findall(r"[a-z0-9][a-z0-9\-]*", joined))
    return bool(words & GROCERY_DOMAIN_TERMS)


def _gauge_domain_hits(asset):
    """量表領域命中集合（詞＋片語），供否決與汽車主題例外共用。"""
    asset = asset or {}
    text = " ".join([
        str(asset.get("title") or ""),
        str(asset.get("tags") or ""),
    ])
    words = _domain_words(text)
    hits = set(words & GAUGE_DOMAIN_TERMS)
    normalized = re.sub(r"[^a-z0-9]+", " ", text.lower())
    for phrase in GAUGE_DOMAIN_PHRASES:
        if re.sub(r"[^a-z0-9]+", " ", phrase) in normalized:
            hits.add(phrase)
    return hits


def asset_has_gauge_domain(asset):
    """標題／標籤是否屬於量表錯配領域（車諾比／核電／軍武／咖啡機儀表）。

    任一強詞或片語命中即成立；「dashboard」單獨出現也算（汽車儀表板
    同樣是溫度計場景的錯配），查詢本身含汽車主題時由呼叫端放行。
    """
    return bool(_gauge_domain_hits(asset))


def query_has_gauge_domain(query, terms=None):
    """查詢或編輯器建議詞是否本身就是量表領域主題（核電／咖啡／軍武）。"""
    texts = [str(query or "")]
    texts.extend(str(term or "") for term in (terms or []))
    joined = " ".join(texts).lower()
    words = set(re.findall(r"[a-z0-9][a-z0-9\-]*", joined))
    if words & GAUGE_DOMAIN_TERMS:
        return True
    return _domain_phrase_hit(joined, GAUGE_DOMAIN_PHRASES)


def query_has_car_theme(query, terms=None):
    """查詢或編輯器建議詞是否本身就是汽車主題（dashboard 不否決的例外）。"""
    texts = [str(query or "")]
    texts.extend(str(term or "") for term in (terms or []))
    joined = " ".join(texts).lower()
    words = set(re.findall(r"[a-z0-9][a-z0-9\-]*", joined))
    return bool(words & CAR_THEME_TERMS)


def statistics_evidence_missing(asset, query, terms=None):
    """場景明確要求統計圖表，但素材沒有任何統計證據。

    只有查詢或編輯器建議詞含有統計需求詞（bell curve／statistics 等）
    時才檢查；素材標題／標籤／關鍵字必須含有 chart／graph／statistics
    等證據詞之一，否則視為抽象背景誤配。
    """
    texts = [str(query or "")]
    texts.extend(str(term or "") for term in (terms or []))
    demand_text = " ".join(texts).lower()
    if not _domain_phrase_hit(demand_text, STATISTICS_DEMAND_TERMS):
        return False
    asset = asset or {}
    keywords = asset.get("keywords")
    if isinstance(keywords, (list, tuple, set)):
        keywords = " ".join(str(item) for item in keywords)
    haystack = " ".join([
        str(asset.get("title") or ""),
        str(asset.get("tags") or ""),
        str(keywords or ""),
    ]).lower()
    words = _domain_words(haystack)
    if words & {term for term in STATISTICS_EVIDENCE_TERMS if " " not in term}:
        return False
    return not _domain_phrase_hit(
        haystack, {term for term in STATISTICS_EVIDENCE_TERMS if " " in term}
    )


def domain_mismatch_reason(asset, query, terms=None):
    """Return the domain-mismatch reason or ''.

    Shared by the video path (_editor_keyword_decision) and the image path
    (media_asset_library.fetch_pixabay_image): the Shorts image fallback
    must apply the same vetoes, otherwise COVID photos and supermarket
    stills slip through the image-only keyword + CLIP screening.
    """
    if asset_has_medical_domain(asset) and not query_has_medical_domain(query, terms):
        return "medical_domain_mismatch"
    if asset_has_grocery_domain(asset) and not query_has_grocery_domain(query, terms):
        return "grocery_domain_mismatch"
    if statistics_evidence_missing(asset, query, terms):
        return "statistics_evidence_missing"
    gauge_hits = _gauge_domain_hits(asset)
    if gauge_hits and not query_has_gauge_domain(query, terms):
        # 汽車主題例外：命中只有 "dashboard"（或 car dashboard 片語）且
        # 查詢本身在講車時不否決；其他量表詞（chernobyl／nuclear／
        # military／espresso 等）不受此例外影響。
        car_only = gauge_hits <= {"dashboard", "car dashboard"}
        if not (car_only and query_has_car_theme(query, terms)):
            return "gauge_domain_mismatch"
    return ""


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
        if len(term) > 2:
            # 詞組用子字串精確比對；單詞必須整詞命中，否則 market 會誤中
            # supermarket（見 _editor_word_hit）。連字號詞先轉為空白再比對詞組。
            if " " in term or "-" in term:
                term_hit = term.replace("-", " ") in haystack.replace("-", " ")
            else:
                term_hit = _editor_word_hit(term, haystack)
            if term_hit:
                score += EDITOR_KEYWORD_TERM_POINTS
                matched_terms.append(term)
        for word in _EDITOR_WORD_SPLIT.split(term):
            if len(word) >= 4 and _editor_word_hit(word, haystack):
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