"""簡報規劃與版型相容入口；共用文字／TTS 政策由 scripts.voice_text 維護。"""
import re
from scripts.formatting import (
    format_coin_price,
    format_metric,
    format_mvrv,
    format_usd,
    format_usd_price,
    round_usd,
)
from scripts.voice_text import (
    EXCLUDED_PLATFORMS,
    EXCLUDED_TERMS,
    _EMOTION,
    _CN_DIGIT_MAP,
    _CN_NUMBER_CHARS,
    _EMOTION,
    _EMOTION_TAG,
    _NUMBER,
    _WRONG_DOG_NAME,
    _chinese_number_to_int,
    build_ssml_inner,
    display_text,
    infer_emotion,
    normalize_chinese_numerals,
    plan_dialogue_pitches,
    pronounce_for_tts,
    sanitize_text,
    split_keeping_numbers,
    strip_bracket_tags,
)



# 全片強制深邃暗底：注入到所有投影片 HTML 最頂端，避免網頁載入空檔露出
# 瀏覽器預設白底造成「整片反白」。從第 0 秒到最後一秒都維持護眼暗底。
# 僅在「該頁沒有 B-Roll 實景底片」時使用，作為防白屏保護。
GLOBAL_DARK_CSS = (
    "html, body, .slide-container { background-color: #070B14 !important; "
    "color: #F8FAFC !important; }"
)

# 當該頁有 B-Roll 實景動態影片時，HTML 最外層必須完全透明，讓底層已壓暗的
# Pixabay 1080p 實景影片清晰透出、在文字與卡片後方流動；前景文字與卡片仍保有
# 半透明深色毛玻璃底框（rgba(7, 11, 20, 0.72)）維持高對比可讀。
GLOBAL_TRANSPARENT_CSS = (
    "html, body, .slide-container { background: transparent !important; "
    "color: #F8FAFC !important; }"
)


def dark_css(has_broll=False):
    """依該頁是否有 B-Roll 底片，回傳透明或實心暗底的頂層 CSS。"""
    return GLOBAL_TRANSPARENT_CSS if has_broll else GLOBAL_DARK_CSS




def tutorial_badge(ep_id):
    """教學片標題列：系列徽章與課號。"""
    return f"【幣看深潛｜系統教學】{ep_id}"


TUTORIAL_LAYOUTS = ("impact", "compare", "steps", "chart")

# ── B-Roll 實景底圖關鍵字 ──────────────────────────────
# 純技術圖表頁（chart_spotlight）保留圖表專注度，broll_query 設為空字串；
# 新聞故事、宏觀經濟、心理博弈等非純圖表頁自動給 2～3 個英文畫面關鍵字。
BROLL_KEYWORD_POOL = {
    "news": ["stock market", "cryptocurrency", "data center"],
    "macro": ["global finance", "abstract technology", "stock exchange"],
    "psychology": ["trader emotion", "stock market panic", "abstract technology"],
    "debate": ["trading screen", "bitcoin", "financial district"],
    "history": ["stock chart", "data center", "abstract technology"],
    "story": ["cryptocurrency", "server room", "global finance"],
}


def assign_broll_query(slide):
    """依本頁口播主題產生具體英文素材查詢；沒有可辨識主題就不硬塞素材。"""
    slide = slide or {}
    title = str(slide.get("title") or "")
    body = str(slide.get("body") or "")
    source = f"{title} {body}".lower()

    assets = (
        (("比特幣", "bitcoin", "btc"), "bitcoin"),
        (("以太坊", "以太幣", "ethereum", "ether", "eth"), "ethereum"),
        (("瑞波幣", "瑞波", "ripple", "xrp"), "xrp"),
        (("卡爾達諾", "艾達幣", "cardano", "ada"), "cardano"),
        (("大零幣", "零幣", "zcash", "zec"), "zcash"),
        (("solana", "solana"), "solana"),
    )
    asset = next(
        (
            name for terms, name in assets
            if any(term in source for term in terms if len(term) > 3)
            or any(
                re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", source)
                for term in terms if len(term) <= 3
            )
        ),
        "",
    )

    # 事件／場景優先於幣種名稱：提到 BTC 的駭客事件，應找資安畫面而非一般幣價圖。
    topic_rules = (
        # 先辨識貸款抵押與槓桿清算，避免長段口播裡偶爾提到「礦工」
        # 就把整頁金融風險事件錯配成挖礦機房素材。
        (("質押借款", "抵押借款", "抵押品", "抵押", "借款", "貸款", "bitcoin-backed loan", "collateral loan", "lending"),
         "bitcoin backed loan, institutional crypto lending, digital asset collateral"),
        (("槓桿", "清算", "爆倉", "保證金", "margin call", "liquidation", "leveraged position", "leveraged trading", "derivatives"),
         "crypto derivatives liquidation, margin call trading, leveraged position risk"),
        (("駭客", "黑客", "攻擊", "漏洞", "遭竊", "被盜", "資安", "cybersecurity", "hack", "breach"),
         "cybersecurity breach, server security, cyber attack"),
        (("挖礦", "礦工", "算力", "礦場", "mining", "miner", "hashrate"),
         "bitcoin mining rigs, mining facility, mining hardware"),
        (("交易所", "binance", "coinbase", "okx", "交易平台", "exchange"),
         "cryptocurrency exchange, crypto trading platform, exchange order book"),
        (("穩定幣", "usdt", "usdc", "支付", "清算", "stablecoin"),
         "stablecoin payment, digital payment, fintech payment network"),
        # 新增更細的鏈上與產業事件，避免 DeFi／質押／解鎖等主題只配到泛用幣價畫面。
        (("質押", "staking", "staked", "validator", "驗證者", "委託", "proof of stake"),
         "crypto staking, blockchain validator node, proof of stake"),
        (("defi", "去中心化金融", "流動性池", "yield farming", "tvl", "收益農場"),
         "decentralized finance liquidity pool, defi yield farming, blockchain finance"),
        (("代幣解鎖", "token unlock", "vesting", "解鎖", "釋放供給", "代幣釋放"),
         "crypto token vesting unlock, token distribution, blockchain token allocation"),
        (("layer 2", "layer-2", "l2", "rollup", "二層網路", "二層擴容", "擴容"),
         "ethereum layer 2 scaling, blockchain rollup network, crypto layer two"),
        (("零知識", "zero knowledge", "zk proof", "隱私", "privacy", "匿名交易"),
         "zero knowledge proof, blockchain privacy technology, cryptography"),
        (("監管", "法規", "合規", "訴訟", "sec 訴訟", "sec lawsuit", "sec approval", "sec filing", "regulation", "compliance", "legislation"),
         "crypto regulation, financial regulator, digital asset legislation"),
        (("rwa", "real world asset", "資產代幣化", "代幣化債券", "tokenization"),
         "real world asset tokenization, tokenized bonds, blockchain asset tokenization"),
        (("機構採用", "企業儲備", "公司財庫", "institutional", "corporate treasury", "institutional adoption"),
         "institutional cryptocurrency investment, corporate bitcoin treasury, digital asset custody"),
        (("觀望資金", "避險防線", "資金防線", "現金部位", "等待進場", "風險控管"),
         "institutional investors holding cash, financial risk management, crypto portfolio hedging"),
        (("大戶", "巨鯨", "機構", "機構持倉", "籌碼", "持倉變化", "whale", "institutional position"),
         "cryptocurrency institutional investors, crypto whale wallet activity, digital asset order book"),
        (("散戶", "追高", "fomo", "套牢", "停損", "割肉", "零售投資人"),
         "retail crypto traders watching price screens, cryptocurrency market volatility, trading floor"),
        (("情緒反轉", "市場情緒", "恐慌指數", "貪婪指數", "情緒溫度"),
         "crypto market sentiment analytics, fear and greed index trading screen, cryptocurrency trader reaction"),
        # A title explicitly about quantum computing must not be misclassified
        # as ordinary ECDSA merely because it also mentions Bitcoin signatures.
        (("格密碼", "lattice", "post quantum", "後量子", "anthropic", "ai research"),
         "post quantum cryptography research, cryptography laboratory, AI research lab"),
        (("量子", "quantum", "quantum computing", "量子電腦"),
         "quantum computing cybersecurity, cryptography security, quantum computer"),
        # When a slide compares ECDSA/Schnorr with SHA-256, signature security is
        # the visual subject; keep this rule ahead of the mining/hash rule.
        (("ecdsa", "schnorr", "signature", "簽章", "私鑰", "橢圓曲線"),
         "digital signature verification, cryptographic key signing, software security code"),
        (("sha-256", "sha256", "hash", "雜湊", "nonce", "hashing"),
         "bitcoin mining hardware, bitcoin hash calculation, bitcoin mining facility"),
        (("巨鯨", "鏈上", "錢包", "地址", "轉帳", "轉賬", "onchain", "whale", "wallet"),
         "blockchain transaction, crypto wallet, onchain data"),
        (("etf", "現貨基金", "資金流入", "資金流出", "基金申購", "基金贖回"),
         "bitcoin ETF trading, fund flows, institutional investment"),
        (("聯準會", "美聯儲", "fed", "利率", "降息", "升息", "通膨", "通胀"),
         "federal reserve, central bank, interest rate decision"),
        (("恐慌", "貪婪", "追高", "拋售", "情緒", "散戶", "panic", "sentiment", "selloff"),
         "crypto market panic, trader sentiment, market selloff"),
        (("宏觀", "經濟", "流動性", "美元", "債券", "macro", "liquidity", "bond"),
         "global economy, bond market, dollar index"),
    )
    for terms, query in topic_rules:
        if any(term in source for term in terms):
            if asset:
                # Keep the coin/entity in every alternative query. Splitting a comma-separated
                # phrase used to drop the entity from later searches (e.g. "mining facility"),
                # allowing unrelated generic footage to pass as a match.
                contextual_phrases = [part.strip() for part in query.split(",") if part.strip()]
                prefixed_phrases = [
                    phrase if re.match(rf"^{re.escape(asset)}(?:\s|$)", phrase, re.IGNORECASE)
                    else f"{asset} {phrase}"
                    for phrase in contextual_phrases
                ]
                return ", ".join(prefixed_phrases)
            return query

    bearish = any(term in source for term in (
        "熊市", "空頭", "空方", "下跌趨勢", "熊市反彈", "暴跌", "急跌",
        "跌破", "下挫", "回檔", "回撤", "賣壓", "拋售", "下跌", "崩盤",
        "bear market", "downtrend", "bearish", "price decline", "selloff",
    ))
    bullish = any(term in source for term in (
        "牛市", "多頭", "多方", "上升趨勢", "暴漲", "急漲", "突破",
        "上漲", "反彈", "拉升", "飆升", "bull market", "uptrend", "bullish", "price rally",
    ))
    if asset and bearish:
        return (
            f"{asset} bear market selloff, "
            f"{asset} price decline trading chart, crypto market downtrend"
        )
    if asset and bullish:
        return (
            f"{asset} bull market rally, "
            f"{asset} price surge trading chart, crypto market uptrend"
        )
    if asset:
        return (
            f"{asset} cryptocurrency coin, "
            f"{asset} blockchain network, "
            f"{asset} trading chart"
        )
    return ""

# 每種節目敘事形式對應不同的整集視覺主題；不只換投影片內容，也換主畫面構圖。
VISUAL_STYLE_BY_FORMAT = {
    "debate": "debate",
    "history_mirror": "archive",
    "deep_story": "editorial",
    "psychology_flow": "psychology",
    "case_file": "investigation",
    "data_detective": "terminal",
    "scenario_lab": "scenario",
    "myth_busting": "editorial",
    "capital_flow": "data",
    "volatility_lab": "terminal",
}


def visual_style_for_format(format_id):
    """將節目形式轉成主影片整集視覺模板，未知模式採用紀錄片風格。"""
    return VISUAL_STYLE_BY_FORMAT.get(str(format_id or ""), "editorial")

DAILY_LAYOUTS = (
    "quote_impact", "versus_split", "news_highlight", "metric_cards",
    "process_flow", "timeline", "bar_comparison", "metric_spotlight",
)

DAILY_STORY_BEATS = {
    "debate": [
        ("多頭論點先過第一關", "focus"), ("空頭反證：量價有沒有跟上", "compare"),
        ("雙方真正分歧的價位", "btc_structure"), ("現貨與槓桿誰在主導", "bars"),
        ("最強反方證據", "focus"), ("多頭還缺哪個確認", "focus"),
        ("兩種走法的觸發條件", "focus"), ("交鋒後留下的結論", "focus"),
    ],
    "history_mirror": [
        ("今天的結構與過去哪裡相似", "btc_structure"), ("當時市場處於哪個階段", "focus"),
        ("歷史上籌碼如何換手", "bars"), ("相似走勢曾出現的陷阱", "compare"),
        ("這次與歷史最大的不同", "focus"), ("哪些條件不能直接類比", "focus"),
        ("歷史劇本的驗證價位", "focus"), ("這次不能忽略的變數", "focus"),
    ],
    "deep_story": [
        ("事件發生：先還原時間線", "compare"), ("誰受影響、誰可能受益", "focus"),
        ("資金流向透露的第二層訊息", "bars"), ("事件如何傳導到 BTC", "btc_structure"),
        ("市場可能忽略的反作用力", "focus"), ("哪些說法仍缺乏證據", "focus"),
        ("事件後續的三個觀察點", "focus"), ("調查結論：目前能確定什麼", "focus"),
    ],
    "psychology_flow": [
        ("追高資金正在承擔什麼", "focus"), ("恐慌賣壓從哪裡來", "bars"),
        ("觀望資金等待哪個訊號", "compare"), ("情緒與價格的落差", "btc_structure"),
        ("散戶最容易誤判的地方", "focus"), ("籌碼可能在哪裡換手", "focus"),
        ("情緒反轉需要什麼條件", "focus"), ("把情緒轉成可執行紀律", "focus"),
    ],
    "case_file": [
        ("案件現場：今天發生了什麼", "compare"), ("第一份證據：價格留下的痕跡", "btc_structure"),
        ("第二份證據：資金去了哪裡", "bars"), ("時間線：事件如何逐步發酵", "focus"),
        ("嫌疑假說：多方解讀", "focus"), ("反證：空方如何拆解", "compare"),
        ("尚未解開的關鍵問題", "focus"), ("目前證據支持哪個結論", "focus"),
    ],
    "data_detective": [
        ("先找出最不合理的數字", "compare"), ("拆開數字背後的分母", "focus"),
        ("價格與成交量是否說同一件事", "bars"), ("鏈上指標能否交叉驗證", "btc_structure"),
        ("資料支持的解釋", "focus"), ("資料尚不能證明的部分", "focus"),
        ("下一個能推翻假說的數據", "focus"), ("數據調查暫時結案", "focus"),
    ],
    "scenario_lab": [
        ("基準情境：市場維持現狀", "btc_structure"), ("上行情境：需要哪些條件", "focus"),
        ("下行情境：風險如何擴散", "compare"), ("三種情境的觸發價位", "focus"),
        ("哪個指標最先發出警報", "bars"), ("情境失效的判斷方式", "focus"),
        ("未來 24 小時決策樹", "focus"), ("不預測方向，只定義應對", "focus"),
    ],
    "myth_busting": [
        ("市場今天最流行的說法", "impact_quote"), ("這個說法忽略了什麼", "compare"),
        ("拿價格數據來驗證", "btc_structure"), ("再用資金數據交叉檢查", "bars"),
        ("哪些部分是真的", "focus"), ("哪些部分被過度延伸", "focus"),
        ("如果看錯，會先出現什麼", "focus"), ("拆完迷思後的實際結論", "focus"),
    ],
    "capital_flow": [
        ("資金入口：新增流動性在哪", "bars"), ("穩定幣供給透露的訊號", "focus"),
        ("現貨買盤是否真的進場", "compare"), ("槓桿資金正在放大什麼", "btc_structure"),
        ("資金從哪個市場流向哪裡", "focus"), ("流入不等於立即上漲", "focus"),
        ("下一個資金流向觀察點", "focus"), ("資金地圖給出的結論", "focus"),
    ],
    "volatility_lab": [
        ("波動突然放大的位置", "btc_structure"), ("哪一側部位最脆弱", "compare"),
        ("清算與成交量的連鎖反應", "bars"), ("支撐失守後的傳導路徑", "focus"),
        ("反向擠壓需要什麼條件", "focus"), ("波動收斂還是準備再擴張", "focus"),
        ("高波動下的三個風險點", "focus"), ("把波動轉成風險界線", "focus"),
    ],
}

def opening_conflict_body(mdata):
    """第 1 頁只放情緒和價格有沒有打架，不放免責大字。"""
    mdata = mdata or {}
    price = format_usd(mdata.get("cur_p")) if mdata.get("cur_p") not in (None, "") else "比特幣"
    pct = mdata.get("btc_pct")
    move = f"{float(pct):+.2f}%" if isinstance(pct, (int, float)) else ""
    fear = mdata.get("fng_num")
    fear_name = ""
    today_fng = mdata.get("today_fng") or {}
    if isinstance(today_fng, dict):
        fear_name = str(today_fng.get("value_classification") or "")
    fear_line = f"恐慌指數 {int(fear)} {fear_name}".strip() if isinstance(fear, (int, float)) else "情緒溫度"
    conflict = f"{fear_line}，比特幣 {price} {move}".strip("， ")
    focus = "先看情緒和價格有沒有走在一起"
    if isinstance(pct, (int, float)) and isinstance(fear, (int, float)):
        price_down = float(pct) < 0
        fear_high = float(fear) >= 55
        fear_low = float(fear) < 40
        if price_down and fear_low:
            focus = "價格先退，恐慌指數還沒跟上"
        elif (not price_down) and fear_high:
            focus = "價格還撐著，情緒已經偏熱"
        else:
            focus = "情緒和價格今天站在同一邊"
    return f"{conflict}\n{focus}"


def assign_daily_layout(slide, index=0):
    """依內容證據選擇八種正式版型；資料不足時退回引言，不為湊版型而硬套。"""
    slide = slide or {}
    explicit = str(slide.get("layout_type") or "").strip().lower()
    if explicit in DAILY_LAYOUTS:
        return explicit
    chart = slide.get("chart")
    title = str(slide.get("title") or "")
    body = str(slide.get("body") or slide.get("content") or "")
    hint = str(slide.get("layout") or slide.get("visual_layout") or "").strip().lower()
    context = title + " " + body
    if hint in {"process", "process_flow", "flow"} or (
        ("先" in context and "再" in context)
        or any(word in context for word in ("流程", "傳導", "交易路徑", "如何運作", "生命週期", "第一步", "第二步"))
    ):
        return "process_flow"
    if hint in {"timeline", "timeline_steps"} or any(word in context for word in (
        "時間線", "歷程", "演進", "此前", "隨後", "之後", "同日", "階段",
    )) or re.search(r"(?:19|20)\d{2}年|\d{1,2}月\d{1,2}日", context):
        return "timeline"
    if chart == "bars" or any(word in context for word in (
        "漲跌幅比較", "幣種比較", "市值排名", "占比比較",
    )):
        return "bar_comparison"
    if any(word in context for word in ("新聞", "報導", "消息", "宣布", "監管", "機構", "協議")):
        return "news_highlight"
    if chart == "compare" or any(word in context for word in (
        "對比", "分歧", "多空", "多頭", "空頭", "反方", "相較",
    )):
        return "versus_split"
    if chart in ("dual", "dca") or any(word in context for word in ("多項指標", "數據總表", "指標一覽")):
        return "metric_cards"
    if chart in ("btc_structure", "btc_rsi", "gauge") or re.search(
        # 數字含千分位逗號（47,795／3,170／1,211）與億／萬／枚單位
        # （5.709億美元、1,211枚）：舊正則認不得逗號與億／萬／枚，
        # 數據頁被誤判成引言（2026-12-13）。
        r"\d[\d,]*(?:\.\d+)?\s*(?:%|％|億美元|萬美元|億元|萬元|億|萬|美元|USD|RSI|倍|點|枚)",
        context, flags=re.I,
    ):
        return "metric_spotlight"
    if chart:
        return "metric_cards"
    return "quote_impact"


def alternate_daily_layout(slide, current_layout):
    """同一集連續兩幕同一版型時，依內容改選下一個支援的版型。

    依內容證據排優先序：多組數字 → metric_cards，新聞關鍵詞 → news_highlight，
    日期／事件 → timeline，流程詞 → process_flow，單一關鍵數字 → metric_spotlight。
    候選版型與當前版型相同時跳過（改選的目的就是換版型，回到同一版等於沒改；
    2026-12-13：結論頁因「協議」一詞又選回 news_highlight，重複未解）。
    內容不足以支撐任何其他版型時回傳原版型（寧可重複，不硬湊）。
    數字含千分位逗號與億／萬／枚單位（3,170萬美元、1,211枚）。
    """
    slide = slide or {}
    title = str(slide.get("title") or "")
    body = str(slide.get("body") or slide.get("content") or "")
    context = title + " " + body
    numbers = re.findall(
        r"\d[\d,]*(?:\.\d+)?\s*(?:%|％|億美元|萬美元|億元|萬元|億|萬|美元|USD|倍|點|枚)",
        context,
    )
    candidates = []
    if len(numbers) >= 2:
        candidates.append("metric_cards")
    if any(word in context for word in ("新聞", "報導", "消息", "宣布", "監管", "機構", "協議")):
        candidates.append("news_highlight")
    if re.search(r"(?:19|20)\d{2}年|\d{1,2}月\d{1,2}日|時間線|歷程|演進", context):
        candidates.append("timeline")
    if any(word in context for word in ("流程", "傳導", "第一步", "第二步", "如何運作", "生命週期")):
        candidates.append("process_flow")
    if numbers:
        candidates.append("metric_spotlight")
    if any(word in context for word in ("對比", "分歧", "多空", "相較", "反方")):
        candidates.append("versus_split")
    for candidate in candidates:
        if candidate != current_layout:
            return candidate
    return current_layout


_NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])[-+]?\d[\d,]*(?:\.\d+)?\s*(?:%|％|億美元|萬美元|億元|萬元|萬枚|億枚|美元|美金|萬|億|兆|元|枚|顆|倍|點|%|％)?")


def synthesize_visual_elements(layout, title, body, visual_elements):
    """為解析出的版型補齊結構化內容（2026-12-13 修復 14 張全 impact_quote）。

    劇本的 visual_elements 經常是空的，版型 builder 拿不到 cards／bars／
    events／label+value 就全部退回 impact_quote。補齊的內容只取自本頁已有的
    標題與口播短句（數字、句子皆來自旁白，不捏造新數字、新主張）；已有欄位
    絕不覆蓋；versus_split 沒有明確正反論點時不硬湊，留空讓它誠實退回。
    """
    elements = dict(visual_elements) if isinstance(visual_elements, dict) else {}
    lines = [line.strip() for line in str(body or "").splitlines() if line.strip()]
    title_text = str(title or "").strip()

    def _numbers_in(text):
        return [token.strip() for token in _NUMBER_TOKEN_RE.findall(str(text or "")) if token.strip()]

    if layout in ("metric_spotlight", "metric_cards"):
        if layout == "metric_spotlight":
            if not elements.get("label") or not elements.get("value"):
                for line in [title_text] + lines:
                    found = _numbers_in(line)
                    if found:
                        elements.setdefault("label", title_text or line)
                        elements.setdefault("value", found[0])
                        elements.setdefault("context", lines[0] if lines else "")
                        break
        else:
            cards = elements.get("cards") if isinstance(elements.get("cards"), list) else []
            if len(cards) < 2:
                built = []
                # 一行可能含多個指標（「RSI 58、資金費率0.01%」），按頓號／逗號
                # 切成片段，每個帶數字的片段一張卡。
                fragments = []
                for line in lines:
                    fragments.extend(
                        piece.strip() for piece in re.split(r"[、，；;]", line)
                        if piece.strip()
                    )
                if not fragments:
                    fragments = lines
                for fragment in fragments:
                    found = _numbers_in(fragment)
                    if found:
                        label = re.sub(r"[-+]?\d[\d,]*(?:\.\d+)?\s*(?:%|％|億美元|萬美元|億元|萬元|萬枚|億枚|美元|美金|萬|億|兆|元|枚|顆|倍|點)?", "", fragment).strip(" ，、；：")
                        built.append({"label": label or fragment, "value": found[0], "detail": fragment})
                    if len(built) >= 3:
                        break
                if len(built) >= 2:
                    elements["cards"] = built
    elif layout == "news_highlight":
        if not elements.get("headline") or not elements.get("excerpt"):
            elements.setdefault("source", "幣看深潛")
            elements.setdefault("headline", title_text)
            elements.setdefault("excerpt", lines[0] if lines else "")
            elements.setdefault("takeaway", lines[-1] if len(lines) > 1 else "")
    elif layout in ("timeline", "timeline_steps", "timeline_visual"):
        events = elements.get("events") if isinstance(elements.get("events"), list) else []
        if len(events) < 2:
            built = [
                {"time": "", "title": line, "detail": ""}
                for line in lines[:4]
            ]
            if len(built) >= 2:
                elements["events"] = built
    elif layout == "process_flow":
        steps = elements.get("steps") if isinstance(elements.get("steps"), list) else []
        if len(steps) < 2:
            built = [
                {"label": f"步驟 {index + 1}", "detail": line}
                for index, line in enumerate(lines[:4])
            ]
            if len(built) >= 2:
                elements["steps"] = built
    elif layout in ("bar_comparison",):
        bars = elements.get("bars") if isinstance(elements.get("bars"), list) else []
        if len(bars) < 2:
            built = []
            # 一行可能含多組比較（「比特幣漲2.82%，以太幣漲1.5%」），按頓號／
            # 逗號切成片段，每個帶數字的片段一根柱。
            fragments = []
            for line in lines:
                fragments.extend(
                    piece.strip() for piece in re.split(r"[、，；;]", line)
                    if piece.strip()
                )
            if not fragments:
                fragments = lines
            for fragment in fragments:
                found = _numbers_in(fragment)
                if found:
                    try:
                        numeric = float(found[0].replace(",", "").rstrip("%％億萬美元枚顆倍點元"))
                    except ValueError:
                        continue
                    label = re.sub(r"[-+]?\d[\d,]*(?:\.\d+)?\s*(?:%|％|億美元|萬美元|億元|萬元|萬枚|億枚|美元|美金|萬|億|兆|元|枚|顆|倍|點)?", "", fragment).strip(" ，、；：")
                    built.append({"label": label or fragment, "value": found[0], "numeric_value": numeric, "unit": "", "detail": fragment})
                if len(built) >= 4:
                    break
            if len(built) >= 2:
                elements["bars"] = built
    elif layout in ("quote_impact", "impact_quote"):
        # 中央引言卡不得重複標題：quote 取第一個與標題不重疊的內文句，
        # supporting_points 同樣去掉標題重述；全部重疊時 quote 才退回標題
        # （成品仍會重複，由 main_renderer 依 _quote_body_duplicates_title
        # 標記改走其他版型）。否則 episode.tsx 的預設引言卡就是
        # 「標題＋中央重複同一標題的空框」（run 49093969374 slide 5／9）。
        if not elements.get("quote"):
            distinct_lines = [
                line for line in lines
                if not _text_covered_by(line, title_text)
            ]
            elements.setdefault("quote", distinct_lines[0] if distinct_lines else title_text)
        if not elements.get("supporting_points"):
            quote_text = str(elements.get("quote") or "")
            elements.setdefault("supporting_points", [
                line for line in lines
                if not _text_covered_by(line, title_text) and line != quote_text
            ])
    return elements


def plan_daily_slides(mdata, show_dca, show_format, dca_body=""):
    """依當日節目模式重排市場快篩，並套用不同敘事分鏡，避免每日固定同一順序。"""
    mdata = mdata or {}
    show_format = show_format or {}
    format_id = show_format.get("id") or "debate"
    beats = DAILY_STORY_BEATS.get(format_id) or DAILY_STORY_BEATS["debate"]
    # 不同節目形式採用不同篇幅，保留該模式最後的結論幕，避免每日固定相同張數。
    beat_counts = {
        "debate": 7, "history_mirror": 6, "deep_story": 7,
        "psychology_flow": 8, "case_file": 8, "data_detective": 7,
        "scenario_lab": 8, "myth_busting": 6, "capital_flow": 7,
        "volatility_lab": 7,
    }
    beat_limit = beat_counts.get(format_id, len(beats))
    if len(beats) > beat_limit:
        beats = beats[:beat_limit - 1] + [beats[-1]]
    price = format_usd(mdata.get("cur_p")) if mdata.get("cur_p") not in (None, "") else "比特幣"
    pct = mdata.get("btc_pct")
    move = f"{float(pct):+.2f}%" if isinstance(pct, (int, float)) else ""
    fear = mdata.get("fng_num")
    today_fng = mdata.get("today_fng") or {}
    fear_name = str(today_fng.get("value_classification") or "") if isinstance(today_fng, dict) else ""
    fear_line = f"恐慌指數 {int(fear)} {fear_name}".strip() if isinstance(fear, (int, float)) else "情緒溫度"
    modules = {
        "fear": {"role":"thermometer","title":f"{fear_line}：市場真的在怕嗎？","accent":"#38bdf8","body":opening_conflict_body(mdata),"chart":"summary"},
        "dual": {"role":"thermometer","title":f"BTC {price}：與 ETH 的相對強弱","accent":"#a78bfa","body":f"{mdata.get('s1') or ''}\n{mdata.get('eth_slide') or ''}".strip(),"chart":"dual"},
        "rotation": {"role":"thermometer","title":f"資金輪動：BTC {move}，誰真的在動？","accent":"#34d399","body":mdata.get("coins_summary") or "安靜的幣種一筆帶過。","chart":"bars"},
    }
    # 不再每集固定掃過恐慌、BTC/ETH、六幣三張快篩；各節目形式只挑與敘事主軸有關的模組。
    module_orders = {
        "debate": ("fear", "dual", "rotation"),
        "history_mirror": ("dual", "rotation"),
        "deep_story": ("rotation", "fear"),
        "psychology_flow": ("fear", "rotation"),
        "case_file": ("dual", "rotation", "fear"),
        "data_detective": ("rotation", "dual"),
        "scenario_lab": ("dual", "fear"),
        "myth_busting": ("fear", "dual"),
        "capital_flow": ("rotation", "dual"),
        "volatility_lab": ("fear", "rotation"),
    }
    slides = [dict(modules[key]) for key in module_orders.get(format_id, module_orders["debate"])]
    mvrv = mdata.get("mvrv") or {}
    if (
        format_id in {"history_mirror", "data_detective", "scenario_lab"}
        and mvrv.get("mvrv_type") == "z_score"
        and mvrv.get("value") is not None
    ):
        slides.append({
            "role": "story",
            "title": f"MVRV Z-Score {float(mvrv['value']):.2f}：{mvrv.get('zone') or '鏈上估值位置'}",
            "accent": "#f59e0b",
            "body": mvrv.get("report") or "以歷史市值標準差衡量 BTC 估值位置",
            "chart": "focus",
        })
    if show_dca:
        slides.append({"role":"dca","title":f"模擬帳本：價格 {price} 對績效的影響","accent":"#fbbf24","body":dca_body or "模擬定期定額帳本。","chart":"dca"})
    accents = ["#fbbf24","#fb7185","#a78bfa","#38bdf8","#f472b6","#34d399","#f59e0b","#e2e8f0"]
    for index, (title, chart) in enumerate(beats):
        slides.append({"role":"story","title":title,"accent":accents[index % len(accents)],"body":show_format.get("title") or title,"chart":chart})
    for idx, slide in enumerate(slides):
        slide["layout"] = assign_daily_layout(slide, idx)
        if slide["layout"] != "versus_clash":
            slide["body"] = limit_slide_body(slide.get("body"))
        slide["broll_query"] = assign_broll_query(slide)
    return slides

def fill_slide_bodies_from_narration(slides, full_script):
    """簡報短句直接取自口播，並保留每個短句所屬 TTS 對話與句內位置。"""
    slide_lines = {}
    current_slide = None
    dialogue_index = 0
    anchor_pattern = re.compile(r"\[SLIDE_(\d+)\]")
    # 接受「男：[serious]」、「男 [serious]：」及獨立一行的 [SLIDE_n]。
    # 不改動錨點順序，也不替缺失錨點補值；只修正模型輸出格式差異造成的漏解析。
    dialogue_pattern = re.compile(
        r"^(男|女)\s*(?:\[[^\]]+\]\s*)*[：:]\s*(.*)$"
    )
    slide_count = len(slides or [])
    anchors = [int(value) for value in anchor_pattern.findall(str(full_script or ""))]
    expected = list(range(1, slide_count + 1))
    if anchors != expected:
        raise RuntimeError(
            "投影片與口播錨點不一致，停止輸出錯配簡報。"
            f" expected={expected}, actual={anchors}"
        )

    for raw_line in str(full_script or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # 模型有時會把錨點獨立輸出，先更新目前頁面，再解析本行或下一行口播。
        anchor_match = anchor_pattern.search(line)
        if anchor_match:
            current_slide = int(anchor_match.group(1))
            line = anchor_pattern.sub("", line).strip()

        match = dialogue_pattern.match(line)
        if not match:
            continue

        spoken = match.group(2).strip()
        # 兼容錨點出現在角色標籤之後、口播文字之前的格式。
        inline_anchor = anchor_pattern.search(spoken)
        if inline_anchor:
            current_slide = int(inline_anchor.group(1))
            spoken = anchor_pattern.sub("", spoken).strip()
        if not spoken:
            continue
        this_dialogue_index = dialogue_index
        dialogue_index += 1
        if current_slide is None:
            continue

        spoken = _EMOTION_TAG.sub("", spoken).strip()
        spoken = sanitize_text(spoken)
        fragments = [
            fragment.strip(" ，、；：。！？!?;")
            for fragment in re.split(r"[，。！？、；：…!?;\n]+", spoken)
        ]
        fragments = [fragment for fragment in fragments if len(fragment) >= 4]
        bucket = slide_lines.setdefault(current_slide, [])
        fragment_count = max(1, len(fragments))
        for fragment_index, fragment in enumerate(fragments):
            condensed = condense_slide_line(fragment)
            if condensed and not any(item["text"] == condensed for item in bucket):
                bucket.append({
                    "text": condensed,
                    "raw_text": fragment,
                    "dialogue_index": this_dialogue_index,
                    "fragment_index": fragment_index,
                    "fragment_count": fragment_count,
                })

    for index, slide in enumerate(slides or [], 1):
        candidates = slide_lines.get(index) or []
        if not candidates:
            raise RuntimeError(
                f"第 {index} 張投影片的 [SLIDE_{index}] 沒有對應口播內容，停止輸出。"
            )
        # 保留總編輯選定的完整標題；只有上游沒有標題時才以口播首句補位。
        if not str(slide.get("title") or "").strip():
            slide["title"] = candidates[0]["text"]
        remaining_candidates = candidates[1:]
        is_versus = (
            slide.get("layout") == "versus_clash"
            or slide.get("layout_type") == "versus_split"
        )
        is_quote = (
            slide.get("layout") in ("impact_quote", "quote_impact")
            or slide.get("layout_type") in ("quote_impact", "impact_quote")
        )
        # 引言版型只用一句完整子句（2026-12-13 修復 Slide 6 引言框拼貼錯誤）：
        # 多個濃縮片段拼在一起會讀成不知所云的句子。
        body_limit = 1 if is_quote else (3 if is_versus else 4)
        if len(remaining_candidates) <= body_limit:
            body_candidates = remaining_candidates
        elif body_limit == 1:
            body_candidates = [remaining_candidates[0]]
        else:
            sample_indexes = [
                round(position * (len(remaining_candidates) - 1) / (body_limit - 1))
                for position in range(body_limit)
            ]
            body_candidates = [remaining_candidates[position] for position in sample_indexes]
        if is_versus and len(body_candidates) < 2:
            # 證據不足時降級為單論點版型；不捏造第二個立場，也不因此中止整集。
            slide["layout"] = "impact_quote"
            print(
                f"[Slide Layout] 第 {index} 張缺少兩個可驗證對照論點，"
                "自動降級為單論點版型，保留已由口播支持的內容。"
            )
        if not body_candidates:
            body_candidates = candidates[:1]
        if is_quote and remaining_candidates:
            # 引言框的內文不得只是標題重述：選第一個與標題不重疊的口播句；
            # 全部重疊時如實標記（_quote_body_duplicates_title），由渲染層
            # 改走其他版型，不硬湊一句重複標題的空框（run 49093969374
            # slide 5／9：標題＋中央重複同一標題，143 秒近乎靜止）。
            distinct = [
                item for item in remaining_candidates
                if not _text_covered_by(item.get("text") or "", slide.get("title") or "")
            ]
            if distinct:
                body_candidates = [distinct[0]]
            else:
                body_candidates = [remaining_candidates[0]]
                slide["_quote_body_duplicates_title"] = True
        if is_quote and body_candidates:
            # 引言框用原文短句，不用自動壓縮（2026-12-13）：壓縮會把詞切斷，
            # 引言要的是完整的一句話。原文 ≤40 字就直接用原文；超過才退回
            # 濃縮版（濃縮版已有詞邊界保護，不會斷詞）。
            chosen = body_candidates[0]
            raw_quote = str(chosen.get("raw_text") or "").strip(" ，、；：。！？")
            if raw_quote and len(raw_quote) <= 40:
                body_candidates = [{**chosen, "text": raw_quote}]
        if (
            is_quote and body_candidates
            and _text_covered_by(body_candidates[0].get("text") or "", slide.get("title") or "")
        ):
            # 單句投影片也會走到這裡：內文就是標題本身，成品必定重複。
            slide["_quote_body_duplicates_title"] = True
        slide["body"] = "\n".join(item["text"] for item in body_candidates)
        slide["_body_timeline"] = body_candidates
        # 每張最多 3 組數字（驗收項目 6）：超量就刪次要數字，從最後一個內文
        # 片段開始刪（標題不動）；標題本身已超量時如實保留，由稽核標示。
        # 「V2」裡的 2 不是一組數字：數字前有 ASCII 字母／數字時不計入。
        _number_group_re = re.compile(r"(?<![A-Za-z0-9])[-+]?\d[\d,]*(?:\.\d+)?")
        while (
            len(_number_group_re.findall(str(slide.get("title") or "")))
            + len(_number_group_re.findall(slide["body"])) > 3
            and len(body_candidates) > 1
        ):
            body_candidates = body_candidates[:-1]
            slide["body"] = "\n".join(item["text"] for item in body_candidates)
            slide["_body_timeline"] = body_candidates
        # 逐句對照＋詞完整性強制檢查：濃縮過程漏網的斷詞行在此修掉或丟掉，
        # 不靠 audit 自報。修完若內文為空，用第一句口播原文（詞邊界截斷）保底。
        repaired = _repair_condensed_lines(body_candidates)
        if len(repaired) != len(body_candidates):
            body_candidates = repaired
        if not body_candidates:
            fallback_item = candidates[0]
            fallback_raw = str(
                fallback_item.get("raw_text") or fallback_item.get("text") or ""
            ).strip(" ，、；：。！？")
            body_candidates = [{
                **fallback_item,
                "text": _truncate_at_token_boundary(fallback_raw, 40) or fallback_item.get("text") or "",
            }]
        slide["body"] = "\n".join(item["text"] for item in body_candidates)
        slide["_body_timeline"] = body_candidates
        # 完整口播片段留給持有拆分（split_long_slide_pages）與逐句重點使用：
        # 引言頁 _body_timeline 只有 1 句，拆分需要其餘口播句才能切出新頁。
        slide["_narration_fragments"] = candidates
        slide["_narration_text"] = " ".join(item["text"] for item in candidates)
        slide["body_source"] = "narration_anchor_distributed"
        slide["title_source"] = "editorial_title_preserved" if slide.get("title") else "narration_anchor_fallback"
        visual_blob = str(slide.get("visual_elements") or {}) + " " + str(slide.get("title") or "")
        visual_numbers = {
            token.replace(",", "").lstrip("+")
            for token in re.findall(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?", visual_blob)
        }
        spoken_numbers = {
            token.replace(",", "").lstrip("+")
            for token in re.findall(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?", slide["_narration_text"])
        }
        missing_numbers = sorted(visual_numbers - spoken_numbers)
        slide["_visual_number_alignment"] = {
            "status": "passed" if not missing_numbers else "fallback",
            "missing_numbers": missing_numbers,
        }
        if missing_numbers:
            number_pattern = r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?"

            def _number_tokens(value):
                return {
                    token.replace(",", "").lstrip("+-")
                    for token in re.findall(number_pattern, str(value or ""))
                }

            title_numbers = _number_tokens(slide.get("title") or "")
            if title_numbers - spoken_numbers:
                # A title with an unsupported number is a factual claim: replace it
                # with the first spoken evidence point and use a safe quote layout.
                slide["title"] = candidates[0]["text"]
                slide["title_source"] = "narration_fallback_numeric_mismatch"
                slide["layout_type"] = "quote_impact"
                slide["layout"] = "impact_quote"
                slide["_layout_type_explicit"] = True
                slide["visual_elements"] = {
                    "quote": candidates[0]["text"],
                    "supporting_points": [item["text"] for item in body_candidates],
                    "speaker_tag": "",
                    "asset_tag": "",
                }
                slide["_visual_number_alignment"]["status"] = "fallback"
                print(
                    f"[Slide Evidence Sync] 第 {index} 張標題含未在口播出現的數字 "
                    f"{sorted(title_numbers - spoken_numbers)}；已安全退回口播證據版型。"
                )
            else:
                # Do not destroy an otherwise valid editorial layout because one
                # optional chart/card/event contains an unsupported number. Remove
                # only the affected field or item, then retain the evidence-backed
                # structure whenever its minimum required elements still exist.
                def _has_unspoken_number(value):
                    if isinstance(value, dict):
                        return any(_has_unspoken_number(item) for item in value.values())
                    if isinstance(value, (list, tuple)):
                        return any(_has_unspoken_number(item) for item in value)
                    return bool(_number_tokens(value) - spoken_numbers)

                def _sanitize_visual_value(value):
                    if isinstance(value, dict):
                        cleaned = {}
                        for key, item in value.items():
                            # Keep a list container and filter only the affected
                            # card/step/event; never discard the entire layout array.
                            if isinstance(item, list):
                                cleaned[key] = _sanitize_visual_value(item)
                            elif not _has_unspoken_number(item):
                                cleaned[key] = _sanitize_visual_value(item)
                        return cleaned
                    if isinstance(value, list):
                        return [
                            _sanitize_visual_value(item)
                            for item in value
                            if not _has_unspoken_number(item)
                        ]
                    return value

                original_elements = slide.get("visual_elements") or {}
                cleaned_elements = _sanitize_visual_value(original_elements)
                slide["visual_elements"] = cleaned_elements if isinstance(cleaned_elements, dict) else {}
                layout = str(slide.get("layout_type") or "").strip()
                elements = slide["visual_elements"]
                valid_structure = {
                    "process_flow": len(elements.get("steps") or []) >= 2,
                    "timeline": len(elements.get("events") or []) >= 2,
                    "versus_split": bool(elements.get("left_points")) and bool(elements.get("right_points")),
                    "metric_cards": len(elements.get("cards") or []) >= 1,
                    "bar_comparison": len(elements.get("bars") or []) >= 2,
                    "metric_spotlight": bool(elements.get("label")) and bool(elements.get("value")),
                    "news_highlight": bool(elements.get("headline")) and bool(
                        elements.get("excerpt") or elements.get("takeaway")
                    ),
                    "quote_impact": bool(elements.get("quote") or elements.get("supporting_points")),
                }
                if not valid_structure.get(layout, True):
                    slide["layout_type"] = "quote_impact"
                    slide["layout"] = "impact_quote"
                    slide["_layout_type_explicit"] = True
                    slide["visual_elements"] = {
                        "quote": candidates[0]["text"],
                        "supporting_points": [item["text"] for item in body_candidates],
                        "speaker_tag": "",
                        "asset_tag": "",
                    }
                    slide["_visual_number_alignment"]["status"] = "fallback"
                    print(
                        f"[Slide Evidence Sync] 第 {index} 張的 {layout or '未知'} 版型"
                        "移除未經口播支持的數值後，結構不足；僅此頁退回口播證據版型。"
                    )
                else:
                    slide["_visual_number_alignment"]["status"] = "sanitized"
                    print(
                        f"[Slide Evidence Sync] 第 {index} 張移除未經口播支持的視覺數值 "
                        f"{missing_numbers}；保留 {layout or '原'} 版型。"
                    )
    return slides



def fill_story_slide_bodies(slides, editorial, news_details, week_lines):
    """依版型填入對應結構化文案：金句幕、VS對決幕、圖表焦點幕、三步驟推演幕。"""
    news = [item for item in (news_details or []) if isinstance(item, dict)]
    weeks = [str(item).strip() for item in (week_lines or []) if str(item).strip()]
    lead = strip_bracket_tags(editorial) or "今天的主軸"
    news_body = ""
    if news:
        news_body = f"利多：{news[0].get('positive') or lead}；風險：{news[0].get('risk') or '單則消息不是買賣指令。'}"
    week_body = "\n".join(weeks[:3]) or lead
    week_cursor = 0
    for idx, slide in enumerate(slides or []):
        if slide.get("role") != "story":
            continue
        title = str(slide.get("title") or "")
        layout = slide.get("layout") or assign_daily_layout(slide, idx)
        slide["layout"] = layout
        if layout == "versus_clash":
            if news_body:
                slide["body"] = news_body
            else:
                slide["body"] = f"利多：{lead}；風險：短線量能若未跟上結構確認，回撤壓力仍在。"
        elif layout == "timeline_steps":
            # 多頁三步驟若都用同一組條件會看起來像空頁；有足夠條件時逐頁輪替。
            if len(weeks) >= 3:
                offset = week_cursor % len(weeks)
                rotated = weeks[offset:] + weeks[:offset]
                slide["body"] = "\n".join(rotated[:3])
            else:
                slide["body"] = week_body
            week_cursor += 1
        else:
            slide["body"] = f"{lead}\n{title}"
    for slide in slides or []:
        if slide.get("layout") != "versus_clash":
            slide["body"] = limit_slide_body(slide.get("body"))
        slide["broll_query"] = assign_broll_query(slide)
    return slides


def build_tutorial_cards(sections, lesson=None):
    """依實際口播長度與知識點切成適量圖卡，每張約 2 到 4 句。"""
    spoken = []
    for section_index, section in enumerate(sections or []):
        for line in section.get("lines") or []:
            spoken.append({
                "section_index": section_index,
                "role": line.get("role") or "男",
                "text": line.get("text") or "",
                "title": section.get("title") or "",
                "bullets": list(section.get("bullets") or []),
            })
    total = len(spoken)
    if total == 0:
        return []
    size = 3
    count = (total + size - 1) // size
    if count > 35:
        size = 4
    elif count < 25 and total >= 50:
        size = 2
    if (total + size - 1) // size > 35:
        size = max(4, (total + 34) // 35)
    lesson = lesson or {}
    myths = list(lesson.get("common_misconceptions") or ["把示意區間當成今天的買點"])
    concepts = list(lesson.get("core_concepts") or ["先看結構，再談價格"])
    cards = []
    for start in range(0, total, size):
        chunk = spoken[start:start + size]
        layout = TUTORIAL_LAYOUTS[len(cards) % 4]
        if len(cards) == 12:
            layout = "chart"
        myth = strip_bracket_tags(myths[len(cards) % len(myths)]) or "不要把示意當成買點"
        truth = condense_slide_line(
            fit_complete_phrase(concepts[len(cards) % len(concepts)], 4, 16, "先看結構再談價格")
        )
        steps = []
        for source in list(chunk[0]["bullets"] or []) + concepts:
            phrase = condense_slide_line(fit_complete_phrase(source, 8, 22, ""))
            if phrase and phrase not in steps:
                steps.append(phrase)
            if len(steps) == 3:
                break
        while len(steps) < 2:
            steps.append(truth)
        cards.append({
            "layout": layout,
            "title": condense_slide_line(fit_complete_phrase(chunk[0]["title"], 4, 16, truth)),
            "headline": truth,
            "myth": myth,
            "truth": truth,
            "steps": steps[:3],
            "lines": [{"role": item["role"], "text": item["text"]} for item in chunk],
        })
    return cards


# 金融數據格式集中於 scripts.formatting；此處匯入以保留舊呼叫介面。




def fit_complete_phrase(text, low, high, fallback):
    """只留下完整短語。不夠或過長時改用備援，不從句子中間硬切。"""
    cleaned = strip_bracket_tags(sanitize_text(text)).strip(" ，、；：。！？")
    pieces = []
    for sentence in re.split(r"[。！？\n]", cleaned):
        sentence = sentence.strip(" ，、；：")
        if not sentence:
            continue
        pieces.append(sentence)
        for clause in re.split(r"[，、；：]", sentence):
            clause = clause.strip()
            if clause and clause not in pieces:
                pieces.append(clause)
    for piece in pieces:
        if low <= len(piece) <= high:
            return piece
    backup = strip_bracket_tags(sanitize_text(fallback)).strip(" ，、；：。！？")
    if backup and len(backup) <= high:
        return backup
    if backup:
        # 備援句也不得硬切：退回完整詞邊界，絕不在 ETF／V2 這類詞中間斷開。
        return _truncate_at_token_boundary(backup, high)
    return "先看結構"


# ── 極簡圖解文案：投影片內文每句不得超過 15 字 ──────────────────────
MAX_SLIDE_LINE = 15
_SLIDE_CLAUSE_SPLIT = re.compile(r"[。！？\n]")
# 常見視覺符號，濃縮時優先保留在短詞前，營造高留白呼吸感。
SLIDE_SYMBOLS = ("🔥", "📈", "📉", "⚡", "🎯", "🧭", "💰", "🐋", "⚖️", "🔍", "⏳", "🚀", "⚠️", "✅", "❓")


def _truncate_at_token_boundary(text, limit):
    """把 text 截到最多 limit 字，但絕不在一個詞／數字中間切斷。

    切點若落在連續 ASCII 字母／數字串（ETF、BTC、V2、47,795）內，或落在
    數字（千分位逗點／小數點）中間，一律退回該串／該數字的開頭。回傳的
    字串可能比 limit 短，但永遠是完整詞（2026-12-13 修復「美國比特幣現貨E」
    「Hylo的V 2」這類斷頭詞）。
    """
    text = str(text or "")
    if len(text) <= limit or limit <= 0:
        return text[:max(0, limit)]
    cut = limit
    # ASCII 連續串內：退回該串開頭。
    if (
        cut < len(text)
        and text[cut - 1].isascii() and text[cut - 1].isalnum()
        and text[cut].isascii() and text[cut].isalnum()
    ):
        while cut > 0 and text[cut - 1].isascii() and text[cut - 1].isalnum():
            cut -= 1
    # 數字中間（千分位／小數點）：退回該數字開頭。
    if (
        cut > 0 and cut < len(text)
        and (text[cut - 1].isdigit() or text[cut - 1] in ",.")
        and text[cut].isdigit()
    ):
        while cut > 0 and (text[cut - 1].isdigit() or text[cut - 1] in ",."):
            cut -= 1
    return text[:cut].rstrip(" ，、；：, ")


def condense_slide_line(text):
    """把一句投影片內文濃縮成 ≤15 字短詞：優先「短詞＋核心數字／對比箭頭」。"""
    cleaned = strip_bracket_tags(sanitize_text(text)).strip(" ，、；：。！？")
    if not cleaned:
        return ""
    clause = next((piece.strip() for piece in _SLIDE_CLAUSE_SPLIT.split(cleaned) if piece.strip()), cleaned)
    candidate = clause or cleaned
    if len(candidate) <= MAX_SLIDE_LINE:
        return candidate
    # 數字 token 含單位（「5.709億美元」是一組數字，不是「5.709」＋殘字）：
    # 用單位感知的 _NUMBER_TOKEN_RE，絕不在數字或單位中間切斷。
    number = _NUMBER_TOKEN_RE.search(candidate)
    if number:
        token = number.group(0)
        if len(token) <= MAX_SLIDE_LINE:
            head = candidate[: candidate.find(token)].strip(" ，、；：")
            budget = max(0, MAX_SLIDE_LINE - len(token))
            if len(head) > budget:
                # head 太長時在自然斷點切；沒有自然斷點時退回完整詞邊界，
                # 絕不硬切出半截詞（2026-12-13 修復「美國比特幣現貨E」）。
                window = head[: budget + 4]
                cut = max(window.rfind(ch) for ch in "，、；：, ")
                head = window[:cut] if cut >= 4 else _truncate_at_token_boundary(head, budget)
            head = head.strip(" ，、；：, ")
            combined = f"{head} {token}".strip()
            # 絕不在數字中間切（2026-12-13 修復「淨流 5.」）：combined 仍超長時
            # 只縮 head，token 永遠完整；head 縮無可縮時只留完整 token。
            if len(combined) > MAX_SLIDE_LINE + 2:
                room = MAX_SLIDE_LINE + 2 - len(token) - 1
                if room >= 4 and head:
                    window = head[:room]
                    cut = max(window.rfind(ch) for ch in "，、；：, ")
                    head = window[:cut] if cut >= 4 else _truncate_at_token_boundary(head, room)
                    head = head.strip(" ，、；：, ")
                    combined = f"{head} {token}".strip() if head else token
                else:
                    combined = token
            if combined:
                return combined
    # 太長又沒有數字：在容差範圍內找最近的標點或空格當自然斷點，
    # 找不到就保留完整子句，寧可略長也不硬切出斷頭句。
    window = candidate[: MAX_SLIDE_LINE + 4]
    cut = max(window.rfind(ch) for ch in "，、；：, ")
    # 斷點若落在數字中間（千分位逗點／小數點後仍是數字），往前退到上一個斷點，
    # 絕不留下「47」這種半截數字（2026-12-13 修復）。
    while (
        cut >= 6 and cut < len(candidate)
        and candidate[cut] in ",."
        and cut + 1 < len(candidate) and candidate[cut + 1].isdigit()
    ):
        cut = max(window[:cut].rfind(ch) for ch in "，、；：, ")
    if cut >= 6:
        return window[:cut].strip(" ，、；：, ")
    return candidate.strip(" ，、；：")


def condensed_line_is_intact(line, source):
    """檢查一句濃縮投影片內文對照原文有沒有被切斷（逐句對照＋詞完整性檢查）。

    回傳問題字串清單（空＝完整）。判定：濃縮句是原文的前綴、且原文緊接著
    的下一個字仍是同一個 ASCII 字母／數字串的一部分（例如濃縮句停在
    「美國比特幣現貨E」，原文接著是「TF」），就是斷詞；數字同理。
    這是像素／OCR 驗收之外的程式內檢查，取代過去 audit 自報 truncated: false
    的假陰性（2026-12-13）。
    """
    line = str(line or "").strip()
    source = str(source or "").strip()
    if not line or not source:
        return []
    issues = []
    if source.startswith(line) and len(line) < len(source):
        next_char = source[len(line)]
        prev_char = line[-1]
        if (
            prev_char.isascii() and prev_char.isalnum()
            and next_char.isascii() and next_char.isalnum()
        ):
            issues.append(
                f"詞被切斷：{line!r} 後面原文還有 {next_char!r}（原文 {source!r}）"
            )
        elif prev_char.isdigit() and next_char.isdigit():
            issues.append(
                f"數字被切斷：{line!r} 後面原文還有 {next_char!r}（原文 {source!r}）"
            )
    # 濃縮時在詞中間插入空格的斷詞（「Hylo的V 2」：原文是連在一起的 V2，
    # 濃縮句卻在 V 與 2 之間加了空格）。把空白去掉後若濃縮句仍是原文前綴，
    # 逐一檢查每個空格：空格兩側在原文裡是相鄰的 ASCII 字母／數字，就是斷詞。
    compact_line = re.sub(r"\s+", "", line)
    compact_source = re.sub(r"\s+", "", source)
    if compact_line and compact_source.startswith(compact_line):
        compact_index = 0
        for char in line:
            if char.isspace():
                if (
                    0 < compact_index < len(compact_source)
                    and compact_source[compact_index - 1].isascii()
                    and compact_source[compact_index - 1].isalnum()
                    and compact_source[compact_index].isascii()
                    and compact_source[compact_index].isalnum()
                ):
                    issues.append(
                        f"詞被空格切斷：{line!r} 在 "
                        f"{compact_source[compact_index - 1]!r} 與 "
                        f"{compact_source[compact_index]!r} 之間多了空格"
                        f"（原文 {source!r}）"
                    )
                    break
                continue
            compact_index += 1
    return issues


def _text_covered_by(text, title):
    """內文句是否只是標題的重述（逐字／高度重疊）：是＝不應再當內文重複上屏。

    與 media/story_slides.py 的 dedupe_slide_lines 同一判定（雙字組重疊
    ≥0.72 或包含度 ≥0.88 即視為重複），plan 層先擋，避免成品出現
    「標題＋中央重複同一標題的空框」（run 49093969374 slide 5／9）。
    """
    def _key(value):
        return "".join(ch.casefold() for ch in str(value or "") if ch.isalnum())

    def _bigrams(value):
        return {value[index:index + 2] for index in range(max(0, len(value) - 1))}

    candidate, headline = _key(text), _key(title)
    if not candidate or not headline:
        return False
    if candidate == headline or candidate in headline or headline in candidate:
        return True
    if len(candidate) >= 10 and len(headline) >= 10:
        candidate_grams, headline_grams = _bigrams(candidate), _bigrams(headline)
        if candidate_grams and headline_grams:
            overlap = len(candidate_grams & headline_grams) / len(candidate_grams | headline_grams)
            containment = len(candidate_grams & headline_grams) / min(len(candidate_grams), len(headline_grams))
            return overlap >= 0.72 or containment >= 0.88
    return False


def _repair_condensed_lines(body_candidates):
    """逐句對照濃縮內文與原文：有斷詞／斷數字的行先以修正後的濃縮重算，
    仍斷就整行丟掉——斷掉的詞絕不上屏（取代過去只靠 audit 自報的假陰性）。"""
    kept = []
    for item in body_candidates or []:
        text = str(item.get("text") or "")
        raw = str(item.get("raw_text") or "")
        if raw and condensed_line_is_intact(text, raw):
            retry = condense_slide_line(raw)
            if retry and not condensed_line_is_intact(retry, raw):
                kept.append({**item, "text": retry})
            continue
        kept.append(item)
    return kept


def validate_slide_body_integrity(body, source_fragments):
    """逐句對照整頁投影片內文與原文片段，回傳所有斷詞／斷數字問題。"""
    issues = []
    sources = [str(item or "").strip() for item in (source_fragments or [])]
    for line in str(body or "").splitlines():
        line = line.strip()
        if not line:
            continue
        for source in sources:
            issues.extend(condensed_line_is_intact(line, source))
    return issues


def limit_slide_body(body):
    """整頁內文逐句濃縮、去重，確保每句不超過 15 字。"""
    condensed = []
    for line in str(body or "").splitlines():
        piece = condense_slide_line(line)
        if piece and piece not in condensed:
            condensed.append(piece)
    return "\n".join(condensed)


def episode_branch_for_layout(layout, *, has_chart_points=False):
    """把 plan 版型對到 Revideo episode.tsx 實際會走的渲染分支。

    episode.tsx 依 layout 子字串分支（bar → metric/data/chart → timeline →
    process → comparison/versus → evidence/news → 其餘預設引言卡），plan 的
    8 種版型名稱與它不完全一致；main_renderer 以這個分支（而非 plan 字串）
    判斷「相鄰是否重複」，否則 plan 寫 5 種、成品只剩同一模板
    （run 49093969374 項目 14）。
    """
    value = str(layout or "").strip().lower()
    if "bar" in value:
        return "bar" if has_chart_points else "metric"
    if "metric" in value or value == "data" or "chart" in value:
        return "metric"
    if "timeline" in value:
        return "timeline"
    if "process" in value:
        return "process"
    if "comparison" in value or "versus" in value:
        return "comparison"
    if "evidence" in value or "news" in value:
        return "evidence"
    return "quote"


def resolve_episode_branch(
    layout, *, prev_branch=None, has_chart_points=False,
    has_metrics=False, has_flow_steps=False, has_temporal=False,
    has_contrast=False, line_count=0,
):
    """在相鄰頁之間決定真正要渲染的版型。

    只比 plan 字串不夠：alternate_daily_layout 會把 metric_spotlight
    換成 metric_cards，字串不同、成品分支卻同是 metric（run 49093969374
    的「5 種版型、成品同一模板」就包含這類假多樣）。這裡以 episode 分支
    為準：與上一頁同分支時，依內容證據改選支援的分支（數據→metric、
    流程→process、時間→timeline、對比→comparison、多行→evidence）；
    內容不足時如實回傳原版型，不硬湊。

    回傳 (render_layout, branch)。
    """
    branch = episode_branch_for_layout(layout, has_chart_points=has_chart_points)
    if branch != prev_branch:
        return layout, branch
    candidates = []
    if has_metrics:
        candidates.append("metric_spotlight")
    if has_flow_steps:
        candidates.append("process_flow")
    if has_temporal:
        candidates.append("timeline")
    if line_count >= 2 and has_contrast:
        candidates.append("versus_clash")
    if line_count >= 2:
        candidates.append("news_highlight")
    for candidate in candidates:
        candidate_branch = episode_branch_for_layout(
            candidate, has_chart_points=has_chart_points
        )
        if candidate_branch != prev_branch:
            return candidate, candidate_branch
    return layout, branch


# 單張投影片持有上限（驗收項目 14／6）：超過就拆頁，不讓一張靜態投影片
# 撐 33–64 秒。拆頁只能在口播片段邊界切（_body_timeline／
# _narration_fragments 的 dialogue_index＋fragment 位置），絕不切斷一句口播。
MAX_SLIDE_HOLD_SECONDS = 30.0
MIN_SPLIT_PAGE_SECONDS = 8.0


def split_long_slide_pages(
    slides, *, dialogue_durations, slide_anchors, total_speech_duration,
    max_hold_seconds=MAX_SLIDE_HOLD_SECONDS,
    min_page_seconds=MIN_SPLIT_PAGE_SECONDS,
):
    """把持有超過上限的投影片在 plan 層拆成多頁。

    輸入 slides 為 fill_slide_bodies_from_narration 後的 visual_slides；
    dialogue_durations 為每句 TTS 實測秒數（依 dialogue_index 排序）；
    slide_anchors 為每頁錨點（dialogue_index＋句內比例，與
    media/timeline.extract_dialogues_and_slide_anchors 同一座標）；
    total_speech_duration 為全部口播秒數。

    回傳 (new_slides, new_anchors, report)：new_anchors 與 new_slides
    一一對應（同樣座標），可直接取代舊的 slide_anchor_positions 與
    slide_count，下游的 slide_start_times／slide_durations／reveal
    時間軸／章節都按新頁數重算，不需改時間軸程式。切不開的頁如實列在
    report["unsplittable"]，不硬湊數字。
    """
    durations = [max(0.0, float(item)) for item in (dialogue_durations or [])]
    starts = []
    cursor = 0.0
    for duration in durations:
        starts.append(cursor)
        cursor += duration
    total = float(total_speech_duration) if total_speech_duration else cursor
    anchors = [float(item) for item in (slide_anchors or [])]

    def anchor_time(position):
        index = int(position)
        fraction = max(0.0, min(1.0, float(position) - index))
        if index < 0:
            return 0.0
        if index >= len(durations):
            return total
        return starts[index] + durations[index] * fraction

    def fragment_time(item):
        try:
            dialogue_index = int(item["dialogue_index"])
            fragment_index = int(item.get("fragment_index", 0))
            fragment_count = max(1, int(item.get("fragment_count", 1)))
        except (KeyError, TypeError, ValueError):
            return None
        if dialogue_index < 0 or dialogue_index >= len(durations):
            return None
        fraction = min(0.95, max(0.0, fragment_index / fragment_count))
        return starts[dialogue_index] + durations[dialogue_index] * fraction

    def fragment_anchor(item):
        try:
            dialogue_index = int(item["dialogue_index"])
            fragment_index = int(item.get("fragment_index", 0))
            fragment_count = max(1, int(item.get("fragment_count", 1)))
        except (KeyError, TypeError, ValueError):
            return None
        return dialogue_index + fragment_index / fragment_count

    def sample_items(items, limit):
        if len(items) <= limit or limit <= 1:
            return list(items[:max(1, limit)])
        positions = [
            round(position * (len(items) - 1) / (limit - 1))
            for position in range(limit)
        ]
        return [items[position] for position in sorted(set(positions))]

    new_slides, new_anchors = [], []
    per_slide, unsplittable = [], []
    holds_before, holds_after = [], []
    pages_added = 0
    slides = list(slides or [])
    for index, slide in enumerate(slides):
        slide = slide if isinstance(slide, dict) else {}
        start_pos = anchors[index] if index < len(anchors) else 0.0
        end_pos = anchors[index + 1] if index + 1 < len(anchors) else float(len(durations))
        start_t, end_t = anchor_time(start_pos), anchor_time(end_pos)
        if index + 1 >= len(anchors):
            end_t = total
        hold = max(0.0, end_t - start_t)
        holds_before.append(round(hold, 3))
        title = str(slide.get("title") or "")
        is_quote = str(slide.get("layout") or slide.get("layout_type") or "") in (
            "quote_impact", "impact_quote",
        )
        pool = list(slide.get("_narration_fragments") or slide.get("_body_timeline") or [])
        seen, deduped = set(), []
        for item in pool:
            if not isinstance(item, dict):
                continue
            key = (item.get("dialogue_index"), item.get("fragment_index"))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        timed = []
        for item in deduped:
            at = fragment_time(item)
            if at is None:
                continue
            if is_quote and _text_covered_by(item.get("text") or "", title):
                continue
            timed.append((at, item))
        timed.sort(key=lambda row: row[0])
        # 錨點可能落在對話中間：本頁第一個片段的起始時間可能早於頁首錨點
        # 時間，下限不卡；只排除明顯屬於下一頁的片段。
        timed = [(at, item) for at, item in timed if at < end_t + 0.05]
        reason = ""
        cuts = []
        if hold <= max_hold_seconds:
            reason = ""
        elif not timed:
            reason = "沒有口播時間軸（_body_timeline／_narration_fragments）可切"
        else:
            chunk_start = start_t
            while end_t - chunk_start > max_hold_seconds:
                candidates = [
                    at for at, _item in timed
                    if chunk_start + min_page_seconds <= at <= chunk_start + max_hold_seconds
                    and end_t - at >= min_page_seconds
                ]
                if not candidates:
                    reason = (
                        "口播片段邊界沒有落在可切區間內"
                        f"（頁長 {hold:.1f}s，剩餘 {end_t - chunk_start:.1f}s）"
                    )
                    break
                cut = max(candidates)
                cuts.append(cut)
                chunk_start = cut
            if reason:
                cuts = []
        if not cuts and hold > max_hold_seconds:
            unsplittable.append({
                "slide": index + 1, "hold_seconds": round(hold, 3), "reason": reason,
            })
            new_slides.append(slide)
            new_anchors.append(start_pos)
            holds_after.append(round(hold, 3))
            per_slide.append({
                "slide": index + 1, "hold_seconds": round(hold, 3),
                "pages": 1, "holds_seconds": [round(hold, 3)],
                "split": False, "reason": reason,
            })
            continue
        boundaries = [start_t] + cuts + [end_t]
        page_holds = [
            round(boundaries[i + 1] - boundaries[i], 3)
            for i in range(len(boundaries) - 1)
        ]
        holds_after.extend(page_holds)
        pages_added += len(page_holds) - 1
        # 每個片段依起始時間歸屬到切點決定的 chunk：切點本身就是某個片段的
        # 起始時間，該片段歸屬下一 chunk；每 chunk 至少含一切點片段，不會空頁。
        chunked = [[] for _ in page_holds]
        for at, item in timed:
            chunk_index = 0
            for cut in cuts:
                if at >= cut - 0.001:
                    chunk_index += 1
                else:
                    break
            chunked[min(chunk_index, len(page_holds) - 1)].append(item)
        for page_number, (chunk_start, chunk_end) in enumerate(
            zip(boundaries[:-1], boundaries[1:])
        ):
            chunk_items = chunked[page_number]
            if page_number == 0:
                page = dict(slide)
                if chunk_items:
                    limit = 1 if is_quote else 4
                    chosen = sample_items(chunk_items, limit)
                    page["body"] = "\n".join(str(item.get("text") or "") for item in chosen)
                    page["_body_timeline"] = chosen
            else:
                page = dict(slide)
                page["title"] = f"{title}（續）" if title else "（續）"
                limit = 1 if is_quote else 4
                chosen = sample_items(chunk_items, limit) if chunk_items else []
                if not chosen and timed:
                    chosen = [timed[0][1]]
                page["body"] = "\n".join(str(item.get("text") or "") for item in chosen)
                page["_body_timeline"] = chosen
                page["_narration_text"] = " ".join(str(item.get("text") or "") for item in chosen)
                page["layout"] = ""
                page["layout_type"] = ""
                page["_layout_type_explicit"] = False
                page["visual_elements"] = {}
                page["body_source"] = "split_long_slide_page"
                page["_split_from"] = index + 1
                page["_split_page"] = page_number + 1
                page.pop("_visual_number_alignment", None)
                page.pop("_quote_body_duplicates_title", None)
                anchor = fragment_anchor(chosen[0]) if chosen else None
                new_anchors.append(
                    anchor if anchor is not None else start_pos
                )
            if page_number == 0:
                new_anchors.append(start_pos)
            new_slides.append(page)
        per_slide.append({
            "slide": index + 1, "hold_seconds": round(hold, 3),
            "pages": len(page_holds), "holds_seconds": page_holds,
            "split": len(page_holds) > 1, "reason": "",
        })
    report = {
        "max_hold_seconds": float(max_hold_seconds),
        "slides_total": len(slides),
        "slides_split": sum(1 for row in per_slide if row["split"]),
        "pages_added": pages_added,
        "max_hold_seconds_before": max(holds_before, default=0.0),
        "max_hold_seconds_after": max(holds_after, default=0.0),
        "holds_before": holds_before,
        "holds_after": holds_after,
        "per_slide": per_slide,
        "unsplittable": unsplittable,
    }
    return new_slides, new_anchors, report


























