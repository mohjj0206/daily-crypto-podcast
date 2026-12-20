"""簡報規劃與版型相容入口；共用文字／TTS 政策由 scripts.voice_text 維護。"""
import re
from scripts.formatting import (
    classify_mvrv_zscore,
    format_coin_price,
    format_metric,
    format_mvrv,
    format_usd,
    format_usd_price,
    round_usd,
)
from scripts.narration_beats import truncate_at_token_boundary as _shared_truncate_at_token_boundary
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
        r"\d[\d,]*(?:\.\d+)?\s*(?:%|％|億美元|萬美元|億元|萬元|億|萬|美元|USD|RSI|倍|點|枚|顆)",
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
    if current_layout == "chart_spotlight":
        # 圖表頁相鄰時畫面是不同數據圖（續頁輪替），不改成文字版型。
        return current_layout
    title = str(slide.get("title") or "")
    body = str(slide.get("body") or slide.get("content") or "")
    context = title + " " + body
    numbers = re.findall(
        r"\d[\d,]*(?:\.\d+)?\s*(?:%|％|億美元|萬美元|億元|萬元|億|萬|美元|USD|倍|點|枚|顆)",
        context,
    )
    candidates = []
    if len(numbers) >= 2:
        candidates.append("metric_cards")
    # 央行／記者會是事件型新聞（例：「日本央行今天：預期1.5%」＋植田
    # 記者會）：只認「新聞／宣布」等詞會漏掉，alternate 找不到候選、
    # 相鄰版型被迫重複。
    if any(word in context for word in (
        "新聞", "報導", "消息", "宣布", "監管", "機構", "協議", "央行", "記者會",
    )):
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
    # 最後備援：三行以上條列本身就是多指標卡的內容證據
    # （2026-12-21 結論頁只有一組帶單位數字、但三行條列，舊邏輯
    # 找不到候選被迫與前頁 metric_spotlight 相鄰重複，validate
    # 紅燈）。只在其他候選都與當前版型相同時才用，避免搶走
    # metric_spotlight 等更合適的改選（12-13 結論頁預算測試）。
    body_lines = [ln for ln in body.splitlines() if ln.strip()]
    if len(body_lines) >= 3 and current_layout != "metric_cards":
        return "metric_cards"
    return current_layout


# 數字 token 含單位（「5.709億美元」是一組數字，不是「5.709」＋殘字；
# 「7月」「6週」也是一組 token，不是「7」「6」——日期／期間不是指標，
# 絕不能被抽成卡片數值或濃縮成孤數字上屏）。單位在前、長的在前，避免
# 「億元」先被「億」吃掉一半。與 media/card_text_budget.py 的
# DATE_DURATION_UNITS 同一組單位，改寫時兩邊同步。
_NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])[-+]?\d[\d,]*(?:\.\d+)?\s*(?:%|％|億美元|萬美元|億元|萬元|萬枚|億枚|美元|美金|季度|小時|分鐘|萬|億|兆|元|枚|顆|倍|點|年|月|週|周|日|天|秒|季)?")
_DATE_DURATION_UNIT_RE = re.compile(r"(?:季度|小時|分鐘|年|月|週|周|日|天|秒|季)$")


def _is_date_duration_token(token):
    """「7月」「6週」「3日」這類日期／期間 token：不是可上屏的獨立指標。"""
    return bool(token) and bool(_DATE_DURATION_UNIT_RE.search(str(token).strip()))


def _metric_number_tokens(text):
    """可當作指標值的數字 token：排除日期／期間（「7月」「6週」不是指標）。"""
    return [
        token for token in _NUMBER_TOKEN_RE.findall(str(text or ""))
        if token.strip() and not _is_date_duration_token(token.strip())
    ]

# 帶量級單位的數字（投影片核心數據）：%／億／萬／美元／元／枚／顆／倍／點／兆。
# 日期、時長、筆數的單位（月／週／日／天／秒／筆／次／個）不算量級單位——
# 「7月」「6週」「1個」裡的數字不是可單獨放大的指標，絕不能只取裸數字
# 當指標值（run 49108840641 slide 11 續「7」、slide 4 續「6」就是這樣來的）。
_MAGNITUDE_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9])[-+]?\d[\d,]*(?:\.\d+)?\s*(?:%|％|億美元|萬美元|億元|萬元|萬枚|億枚|兆美元|兆元|美元|美金|億元|萬元|萬|億|兆|元|枚|顆|倍|點)"
)
# 日期／時長／筆數單位：數字＋單位本身有語意（「7月」「6週」「48小時」），
# 但日期／期間不是指標——plan 層契約（tests/test_plan_text_budget.py）：
# 「7月」「6週」絕不能被抽成卡片數值或柱子；日期組當指標值是
# slide_overlay_plan._extract_hero_metric 的另一份契約（hero metric
# 帶單位呈現），不在這裡。裸數字（「1個」「11筆」）同樣不算核心數據。
def _magnitude_number_search(text):
    """回傳 text 裡第一個帶量級單位的數字 match；沒有就回傳 None。

    裸數字（「1個」「11筆」「7月」裡的 7）不算核心數據，呼叫端應跳過、
    改找後面的量級數字，或整組帶單位使用，絕不把裸數字當指標值。
    """
    return _MAGNITUDE_UNIT_RE.search(str(text or ""))


def _metric_number_token(fragment):
    """從一片口播短句抽出可當指標值的數字，回傳 (value, label) 或 None。

    只認帶量級單位的數字（「5.709億美元」「10%」）；日期／期間
    （「7月」「6週」「48小時」）不是指標，絕不回傳——plan 層契約
    （tests/test_plan_text_budget.py：metric_spotlight／bar 不得把
    日期數字抽成卡片數值）。裸數字（「7」「6」「1」）永遠不回傳——
    孤數字指標語意空洞。label 是去掉該數字後剩下的短語（去頭尾標點）；
    去完為空時回傳原短句。
    """
    text = str(fragment or "").strip()
    if not text:
        return None
    match = _MAGNITUDE_UNIT_RE.search(text)
    if not match:
        return None
    value = re.sub(r"\s+", "", match.group(0))
    label = (text[:match.start()] + text[match.end():]).strip(" ，、；：, ")
    return value, (label or text)


def slide_title_term_mismatches(slide_titles, chapter_titles):
    """對照投影片標題與章節標題的用詞是否一致。

    run 49108840641：slide 13 標題「自動化貨幣」與劇本／章節「AI貨幣」
    不一致——sanitize_text 為了 TTS 發音把 AI 改寫成「自動化」，顯示層
    卻跟著改了（第五輪已修 display_text，但 plan 層仍需一道對照檢查，
    免得別的改寫規則再把標題與章節寫成兩種詞）。目前只對照 AI／自動化
    這組已知衝突詞；回傳每筆不匹配的 {slide_title, chapter_title}。
    """
    mismatches = []
    for slide_title in (slide_titles or []):
        slide_title = str(slide_title or "")
        if "自動化" not in slide_title:
            continue
        for chapter_title in (chapter_titles or []):
            chapter_title = str(chapter_title or "")
            if "AI" in chapter_title:
                mismatches.append({
                    "slide_title": slide_title,
                    "chapter_title": chapter_title,
                    "slide_term": "自動化",
                    "chapter_term": "AI",
                })
    return mismatches


def _metric_number_token_loose(fragment):
    """metric_cards／bar_comparison 用的寬鬆版數字抽取。

    嚴格版 _metric_number_token 只要帶單位的數字；但卡片／柱狀圖的標籤
    本身就是單位語境（「RSI 58」：標籤 RSI 就是單位），裸數字也能當值。
    寬鬆版在嚴格版找不到時退回裸數字，但要同時滿足：
    - 數字本身至少 2 個字元（含小數點／千分位），單一數字「7」「6」「1」
      永遠不當指標值（run 49108840641 的孤數字指標就是這麼來的）；
    - 去掉數字後剩下的標籤至少 2 字，且不是只剩日期／時長單位字
      （「7月」去掉 7 只剩「月」，不算標籤）。
    """
    token = _metric_number_token(fragment)
    if token:
        return token
    text = str(fragment or "").strip()
    if not text:
        return None
    for match in _NUMBER_TOKEN_RE.finditer(text):
        raw = re.sub(r"\s+", "", match.group(0))
        if _is_date_duration_token(raw):
            continue  # 日期／期間（「7月」「48小時」）不是指標，連寬鬆版也不取
        digits = re.sub(r"[^\d]", "", raw)
        if len(raw) < 2 or len(digits) < 2:
            continue
        label = (text[:match.start()] + text[match.end():]).strip(" ，、；：, ")
        if len(label) < 2:
            continue
        if re.fullmatch(r"[月週周日天小時分鐘秒次筆家檔]+", label):
            continue
        return raw, label
    return None
    """比對投影片標題與章節標題的關鍵用詞，回傳 [(頁碼, 投影片標題, 章節標題, 說明)]。

    只比「同一詞的不同寫法」（目前是 AI／自動化這組 TTS 發音替換外洩的
    案例）：投影片寫「自動化貨幣」但章節寫「AI貨幣」，就是顯示層把口播
    發音規則錯用到標題上。回傳空清單＝用詞一致。
    """
    mismatches = []
    for index, (slide_title, chapter_title) in enumerate(
        zip(slide_titles or [], chapter_titles or []), 1
    ):
        slide = str(slide_title or "")
        chapter = str(chapter_title or "")
        if "自動化" in slide and re.search(r"(?<![A-Za-z])AI(?![A-Za-z])", chapter):
            mismatches.append((
                index, slide, chapter,
                "投影片用「自動化」，章節用「AI」：顯示層誤套口播發音規則",
            ))
        elif re.search(r"(?<![A-Za-z])AI(?![A-Za-z])", slide) and "自動化" in chapter:
            mismatches.append((
                index, slide, chapter,
                "投影片用「AI」，章節用「自動化」：兩邊用詞不一致",
            ))
    return mismatches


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
        return [token.strip() for token in _metric_number_tokens(text) if token.strip()]

    def _data_lines(candidate_lines):
        """與標題不重疊的內文句，帶數字的優先排前面（空框引言卡要放數據，
        不是放「拆開來看」「最讓人生氣的部分在這裡」這種無數據開場白）。"""
        distinct = [
            line for line in candidate_lines
            if not _text_covered_by(line, title_text)
        ]
        with_number = [line for line in distinct if _metric_number_token(line)]
        without_number = [line for line in distinct if not _metric_number_token(line)]
        return with_number + without_number, distinct

    if layout in ("metric_spotlight", "metric_cards"):
        if layout == "metric_spotlight":
            if not elements.get("label") or not elements.get("value"):
                # 孤數字指標禁令（run 49108840641 slide 11 續「7」、slide 4
                # 續「6」）：指標值必須是帶量級單位的數字（「10%」、
                # 「5.709億美元」）；日期／期間（「7月」「6週」）不是指標，
                # 絕不當值。找不到量級數字就不補指標，讓版型誠實退回，
                # 不硬湊一個空洞大數字上屏。
                pick = None
                for line in [title_text] + lines:
                    token = _metric_number_token(line)
                    if not token:
                        continue
                    value, label = token
                    pick = (line, value, label)
                    break
                if pick:
                    line, value, label = pick
                    elements.setdefault("label", label or title_text or line)
                    elements.setdefault("value", value)
            # 小框不得只有一個大數字（第六輪 metric 小框 83.0s）：context
            # 取與標題不重疊的數據句，第二個量級數字補成對照卡，讓
            # episode.tsx 的 metric 分支畫出兩張有內容的卡。
            ordered, _distinct = _data_lines(lines)
            if not elements.get("context"):
                context_line = next(
                    (item for item in ordered
                     if str(elements.get("value") or "") not in item),
                    ordered[0] if ordered else "",
                )
                if context_line:
                    elements["context"] = context_line
            if elements.get("value") and not elements.get("comparison_value"):
                for item in ordered:
                    token = _metric_number_token(item)
                    if token and token[0] != str(elements.get("value")):
                        elements.setdefault("comparison_label", token[1] or item)
                        elements.setdefault("comparison_value", token[0])
                        break
        else:
            cards = elements.get("cards") if isinstance(elements.get("cards"), list) else []
            if len(cards) < 2:
                built = []
                # 一行可能含多個指標（「RSI 58、資金費率0.01%」），按頓號／逗號
                # 切成片段，每個帶數字的片段一張卡。裸數字不當指標值。
                fragments = []
                for line in lines:
                    fragments.extend(
                        piece.strip() for piece in re.split(r"[、，；;]", line)
                        if piece.strip()
                    )
                if not fragments:
                    fragments = lines
                for fragment in fragments:
                    token = _metric_number_token_loose(fragment)
                    if token:
                        value, label = token
                        built.append({"label": label or fragment, "value": value, "detail": fragment})
                    if len(built) >= 3:
                        break
                if len(built) >= 2:
                    elements["cards"] = built
    elif layout == "news_highlight":
        # 「核心證據」框不得是標題重播＋自引來源（第六輪 89.0s 空框）：
        # headline 取與標題不重疊的數據句，excerpt／takeaway 取其餘不同
        # 口播短句，source 沒有真實外部來源就留空，不寫「幣看深潛」自引。
        ordered, distinct = _data_lines(lines)
        headline = str(elements.get("headline") or "").strip()
        if not headline or _text_covered_by(headline, title_text):
            headline = ordered[0] if ordered else headline or title_text
            elements["headline"] = headline
        rest = [line for line in distinct if line != headline]
        if not elements.get("excerpt"):
            elements["excerpt"] = "；".join(rest[:2])
        if not elements.get("takeaway"):
            tail = [line for line in rest[2:] if line not in elements["excerpt"]]
            elements["takeaway"] = tail[-1] if tail else (rest[-1] if len(rest) > 2 else "")
        if str(elements.get("source") or "").strip() in ("幣看深潛", "幣圈報報"):
            elements["source"] = ""
        elements.setdefault("supporting_points", rest[:3])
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
                token = _metric_number_token_loose(fragment)
                if token:
                    value, label = token
                    digits = re.sub(r"[^\d.]+", "", value.replace(",", ""))
                    try:
                        numeric = float(digits) if digits else float("nan")
                    except ValueError:
                        continue
                    if numeric != numeric:  # NaN：token 裡沒有可畫成柱狀的數字
                        continue
                    built.append({"label": label or fragment, "value": value, "numeric_value": numeric, "unit": "", "detail": fragment})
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
        # 另外：quote 優先選帶數字的數據句（「週二4.181億」），不是無數據
        # 的開場白（「拆開來看」「最讓人生氣的部分在這裡」）——後者上屏
        # 後既是空框、又與當句燒錄字幕逐字重複。
        if not elements.get("quote"):
            ordered, distinct_lines = _data_lines(lines)
            elements.setdefault("quote", ordered[0] if ordered else title_text)
        if not elements.get("supporting_points"):
            quote_text = str(elements.get("quote") or "")
            elements.setdefault("supporting_points", [
                line for line in lines
                if not _text_covered_by(line, title_text) and line != quote_text
            ])
    return elements


# 每日已生成的數據圖表（build_and_upload 無條件生成 chart_bars／chart_dual
# 與技術圖 price／rsi，main_renderer 依 slide["chart"] 對應 chart_paths）。
# 第六輪根因：Muse 快取劇本的 visual_slides 只有 title／body，沒有 chart／
# chart_spec／visual_type，chart_path 全為 None，圖表 PNG 生成了卻 0 張上屏；
# Gemini 路徑也只有編輯模型主動給 chart_spec 時才有圖。這裡在規劃層依內容
# 相關性確定性指派：chart（ctype 保底 PNG）＋chart_spec（editorial 圖優先）
# ＋visual_type="chart"（否則 B-roll 會在 _select_source_media 蓋掉圖表）。
_DATA_CHART_TYPES = ("btc_structure", "bars", "dual", "btc_rsi")
_DATA_CHART_SPECS = {
    "btc_structure": {"dataset": "btc_price", "chart_type": "line",
                      "title": "BTC 價格走勢", "y_label": "USD", "period": "最近日線"},
    "bars": {"dataset": "major_coin_24h", "chart_type": "bar",
             "title": "六大主流幣 24H 漲跌幅", "y_label": "%", "period": "24H"},
    "dual": {"dataset": "btc_eth_relative", "chart_type": "line",
             "title": "BTC 與 ETH 相對強弱", "y_label": "指數化", "period": "最近日線"},
    "btc_rsi": {"dataset": "btc_rsi", "chart_type": "line",
                "title": "BTC 14 日 RSI", "y_label": "RSI", "period": "最近日線"},
    "stablecoin": {"dataset": "stablecoin_mcap", "chart_type": "line",
                   "title": "穩定幣總市值走勢", "y_label": "USD", "period": "最近日線"},
    "volume": {"dataset": "btc_spot_volume", "chart_type": "area",
               "title": "BTC 現貨成交額走勢", "y_label": "USD", "period": "最近日線"},
}


def _data_chart_candidate(slide):
    """依標題＋內文＋口播判斷最相關的數據圖表，回傳 (score, chart_type)。"""
    text = " ".join(str(slide.get(key) or "") for key in
                    ("title", "body", "_narration_text"))
    title = str(slide.get("title") or "")
    scores = {}

    def add(chart_type, points):
        scores[chart_type] = scores.get(chart_type, 0) + points

    if re.search(r"RSI|超賣|超買|相對強弱指標", text, flags=re.I):
        add("btc_rsi", 5)
    if "穩定幣" in text:
        add("stablecoin", 5)
    coin_symbols = {symbol for symbol in ("BTC", "ETH", "SOL", "XRP", "ADA", "ZEC")
                    if symbol in text}
    if re.search(r"六大|主流幣|資金輪動|幣種比較|山寨幣|漲跌幅比較", text):
        add("bars", 5)
    elif len(coin_symbols) >= 3:
        add("bars", 4)
    if ("以太" in text or "ETH" in text) and ("比特幣" in text or "BTC" in text):
        add("dual", 4)
    elif re.search(r"以太幣|ETH", text):
        add("dual", 2)
    if re.search(r"成交量|成交額|量能|現貨量", text):
        add("volume", 3)
    btc_context = bool(re.search(r"比特幣|BTC", text))
    price_context = bool(re.search(
        r"美元|價格|爆倉|槓桿|支撐|壓力|均線|回撤|跌破|站回|反彈|走勢|"
        r"清算|多單|空單|資金費率|恐懼|貪婪|情緒", text))
    if btc_context and price_context:
        add("btc_structure", 4)
    if re.search(r"\d[\d,]*\s*(?:美元|USD)", title):
        add("btc_structure", 3)
    if not scores:
        return 0, ""
    chart_type = max(scores, key=lambda key: scores[key])
    return scores[chart_type], chart_type


def _apply_data_chart(slide, chart_type):
    slide["chart"] = chart_type
    slide.setdefault("chart_spec", dict(_DATA_CHART_SPECS[chart_type]))
    slide["layout"] = "chart_spotlight"
    slide["layout_type"] = "chart_spotlight"
    slide["_layout_type_explicit"] = True
    slide["composition"] = "chart_support"
    # ctype 保底 PNG 無條件存在，可直接鎖 visual_type；spec-only 圖
    # （stablecoin／volume）等 build_and_upload 生成成功才鎖，避免生成
    # 失敗時連 B-roll 都被擋掉、只剩空框。
    if chart_type in _DATA_CHART_TYPES:
        slide["visual_type"] = "chart"
    slide["_data_chart_assigned"] = chart_type


def assign_daily_data_charts(slides, *, max_charts=5):
    """保證 Daily 有數據圖表上屏（第七輪）：依相關性指派至多 max_charts 張。

    已有 chart_path／chart_spec／真數據 chart 的頁先計入；相關性不足時
    仍保底 2 張（開場市場頁 BTC 價格圖＋一張帶數字的頁），因為 Daily 是
    市場日報、價格圖與當日口播必然相關——第六輪 0 張圖表、空框 54.1%
    就是沒有這道保底。相鄰頁盡量不連續放圖（持有拆分的續頁另行輪替）。
    回傳指派紀錄清單（供 audit／測試），原地修改 slides。
    """
    slides = [slide for slide in (slides or []) if isinstance(slide, dict)]
    if not slides:
        return []
    assigned = []
    chosen_indexes = set()
    for index, slide in enumerate(slides):
        existing = str(slide.get("chart") or "")
        if slide.get("chart_path") or slide.get("chart_spec") or existing in _DATA_CHART_TYPES:
            chart_type = existing if existing in _DATA_CHART_SPECS else "btc_structure"
            _apply_data_chart(slide, chart_type)
            chosen_indexes.add(index)
            assigned.append({"slide": index + 1, "chart": chart_type, "reason": "existing"})
    limit = max(1, min(int(max_charts or 4), len(slides)))
    ranked = sorted(
        ((score, -index, index, chart_type)
         for index, slide in enumerate(slides)
         if index not in chosen_indexes
         and (slide.get("_visual_number_alignment") or {}).get("status") != "fallback"
         for score, chart_type in [_data_chart_candidate(slide)]
         if score >= 3),
        reverse=True,
    )
    for score, _neg, index, chart_type in ranked:
        if len(chosen_indexes) >= limit:
            break
        # 相鄰同型圖表不連派（兩張 BTC 價格圖連放）；高相關（≥5，專屬
        # 數據集如 RSI／穩定幣／六幣）且不同型時不因相鄰被擋。
        adjacent_types = {
            str(slides[chosen].get("chart") or "")
            for chosen in chosen_indexes if abs(index - chosen) == 1
        }
        if chart_type in adjacent_types:
            continue
        if score < 5 and adjacent_types:
            continue
        _apply_data_chart(slides[index], chart_type)
        chosen_indexes.add(index)
        assigned.append({"slide": index + 1, "chart": chart_type,
                         "reason": f"relevance:{score}"})
    # 保底：至少 2 張（頁數不足時 1 張）。先補開場頁，再補帶數字的後段頁。
    floor = min(2, len(slides)) if len(slides) >= 4 else 0
    if len(chosen_indexes) < floor and 0 not in chosen_indexes:
        _apply_data_chart(slides[0], "btc_structure")
        chosen_indexes.add(0)
        assigned.append({"slide": 1, "chart": "btc_structure", "reason": "floor_opening"})
    if len(chosen_indexes) < floor:
        fallback = next(
            (index for index in range(len(slides) - 1, 0, -1)
             if index not in chosen_indexes
             and _metric_number_token(
                 str(slides[index].get("title") or "") + str(slides[index].get("body") or ""))),
            next((index for index in range(len(slides) - 1, 0, -1)
                  if index not in chosen_indexes), None),
        )
        if fallback is not None:
            chart_type = "bars" if fallback % 2 else "dual"
            _apply_data_chart(slides[fallback], chart_type)
            chosen_indexes.add(fallback)
            assigned.append({"slide": fallback + 1, "chart": chart_type,
                             "reason": "floor_fallback"})
    return sorted(assigned, key=lambda row: row["slide"])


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
        spoken = display_text(spoken)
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
        # 引言版型最多用 3 句實質短句（2026-12-13 第五輪修復空框）：
        # 只用 1 句時，卡片就是「標題＋單行引言」的靜態空框（run
        # 49108840641 slide 5／9／11／14，179 秒），且那 1 句常是無數據
        # 的開場白（「拆開來看」「最讓人生氣的部分在這裡」），既空、又與
        # 當句燒錄字幕逐字重複。多句時以「行」呈現（每行是完整濃縮短句），
        # 不是拼成一句話，所以不會出現 2026-12-13 修復的那種拼貼斷句；
        # 選句優先帶數字的數據句，開場白排在後面。
        body_limit = 3 if is_quote else (3 if is_versus else 4)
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
            # 引言框的內文不得只是標題重述：選與標題不重疊的口播句；
            # 全部重疊時如實標記（_quote_body_duplicates_title），由渲染層
            # 改走其他版型，不硬湊一句重複標題的空框（run 49093969374
            # slide 5／9：標題＋中央重複同一標題，143 秒近乎靜止）。
            # 選句優先帶數字的數據句（最多 3 句，分行呈現）：開場白
            # （「拆開來看」「最讓人生氣的部分在這裡」）沒有數據，放上去
            # 就是空框；數據句（「週二4.181億」「Hylo開出10%白帽懸賞」）
            # 才是卡片要補的內容。短開場白（<8 字且無數字）直接跳過，
            # 除非本頁沒有任何數據句。
            distinct = [
                item for item in remaining_candidates
                if not _text_covered_by(item.get("text") or "", slide.get("title") or "")
            ]
            if distinct:
                with_number = [
                    item for item in distinct if _metric_number_token(item.get("text") or "")
                ]
                lead_ins = [
                    item for item in distinct
                    if len(str(item.get("text") or "")) < 8
                    and not _metric_number_token(item.get("text") or "")
                ]
                substantive = with_number + [
                    item for item in distinct
                    if item not in with_number and item not in lead_ins
                ]
                ordered = substantive + [item for item in lead_ins if item not in substantive]
                body_candidates = ordered[:3]
            else:
                body_candidates = [remaining_candidates[0]]
                slide["_quote_body_duplicates_title"] = True
        if is_quote and body_candidates:
            # 引言框用原文短句，不用自動壓縮（2026-12-13）：壓縮會把詞切斷，
            # 引言要的是完整的一句話。原文 ≤40 字就直接用原文；超過才退回
            # 濃縮版（濃縮版已有詞邊界保護，不會斷詞）。多行時每行各自判斷。
            refreshed = []
            for chosen in body_candidates:
                raw_quote = str(chosen.get("raw_text") or "").strip(" ，、；：。！？")
                if raw_quote and len(raw_quote) <= 40:
                    refreshed.append({**chosen, "text": raw_quote})
                else:
                    refreshed.append(chosen)
            body_candidates = refreshed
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
        # 標題—章節用詞對照（見 media/card_text_budget.check_title_term_consistency）：
        # 實測以雙字組覆蓋率比對標題與口播，在真實劇本上誤報 9/14——標題是編輯
        # 性改寫（「今日結論」「監管動作」「失血」等本來就不逐字出現在口播裡），
        # 與「自動化貨幣／AI貨幣」這類真正用詞不一致無法以 n-gram 區分，
        # 因此不接進渲染流程，只留 helper 供人工對照章節標題時使用。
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
    # 數據圖表指派（第七輪）：fill 是 Muse 快取與 Gemini 兩條路徑都會走、
    # 且在 build_and_upload 的 editorial chart 生成之前執行的規劃點；
    # 在這裡指派 chart／chart_spec／visual_type，圖表才真的進時間軸。
    chart_assignments = assign_daily_data_charts(slides)
    if chart_assignments:
        print("[Data Chart] 指派數據圖表上屏：" + "；".join(
            f"S{row['slide']}={row['chart']}({row['reason']})"
            for row in chart_assignments))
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
    cleaned = strip_bracket_tags(display_text(text)).strip(" ，、；：。！？")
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
    backup = strip_bracket_tags(display_text(fallback)).strip(" ，、；：。！？")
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

    實作見 scripts.narration_beats.truncate_at_token_boundary（共用）：
    切點若落在連續 ASCII 字母／數字串（ETF、BTC、V2、47,795）內，或落在
    數字（千分位逗點／小數點）中間，或數字與其單位（「7月」的「月」、
    「5.71億美元」的「億美元」）之間，一律退回該串／該數字的開頭。
    回傳的字串可能比 limit 短，但永遠是完整詞（2026-12-13 修復
    「美國比特幣現貨E」「Hylo的V 2」這類斷頭詞；本輪補上數字—單位切開）。
    """
    return _shared_truncate_at_token_boundary(text, limit)


# 值得當濃縮句核心數字的 token 必須帶單位（%、美元、萬、億…）、小數點
# 或千分位逗點。沒有這些的裸整數（「1」「11」）只是量詞／序數——常見
# 於中文數字正規化把「一個」轉成的「1個」——當核心數字只會產出
# 「Hylo對同 1」「11」這種殘缺 caption（run 49108840641 slide 21）。
_METRIC_TOKEN_CHARS = frozenset("%％億萬兆美元美金枚顆倍點元,.")

def _is_metric_number_token(token):
    """數字 token 是否值得當濃縮句的核心數字（帶單位／小數／千分位）。"""
    return any(char in _METRIC_TOKEN_CHARS for char in str(token or ""))


def condense_slide_line(text):
    """把一句投影片內文濃縮成 ≤15 字短詞：優先「短詞＋核心數字／對比箭頭」。"""
    cleaned = strip_bracket_tags(display_text(text)).strip(" ，、；：。！？")
    if not cleaned:
        return ""
    clause = next((piece.strip() for piece in _SLIDE_CLAUSE_SPLIT.split(cleaned) if piece.strip()), cleaned)
    candidate = clause or cleaned
    if len(candidate) <= MAX_SLIDE_LINE:
        return candidate
    # 只有帶「量級單位」（%、億、萬、美元、元、枚、顆、倍、點、兆）的數字
    # 才是投影片要突出的核心數據。裸數字（尤其數字正規化把「一個」變成
    # 的「1個」）不是核心數據：run 49108840641 的「Hylo對同 1」就是
    # 數字分支在裸「1」上觸發，把整句截成「Hylo對同」＋「1」。裸數字
    # 一律跳過、改找後面帶量級單位的數字；都沒有就走下方自然斷點分支，
    # 寧可整句略長也不硬切出斷頭句。
    number = _magnitude_number_search(candidate)
    if number:
        token = number.group(0).strip()
        if len(token) <= MAX_SLIDE_LINE:
            head = candidate[: number.start()].strip(" ，、；：")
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
            # 光禿數字絕不上屏：combined 只剩 token 本身時退回整句，
            # 寧可略長也不讓一張卡片只剩一個數字（見上方的日期數字說明）。
            if combined and combined != token:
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
        # 逐字對照原文（不是去空白後的壓縮版）：line 的空格若在原文同一
        # 位置也有，就是原文自帶的詞間空格（「gg no re」），不是濃縮插入
        # 的斷詞——舊版對壓縮版比對，會把這種合法空格誤判為斷詞。
        source_index = 0
        for char in line:
            if char.isspace():
                if source_index < len(source) and source[source_index].isspace():
                    source_index += 1
                    continue
                if (
                    0 < source_index < len(source)
                    and source[source_index - 1].isascii()
                    and source[source_index - 1].isalnum()
                    and source[source_index].isascii()
                    and source[source_index].isalnum()
                ):
                    issues.append(
                        f"詞被空格切斷：{line!r} 在 "
                        f"{source[source_index - 1]!r} 與 "
                        f"{source[source_index]!r} 之間多了空格"
                        f"（原文 {source!r}）"
                    )
                    break
                continue
            while source_index < len(source) and source[source_index].isspace():
                source_index += 1
            source_index += 1
        # 句尾殘缺數字（run 49108840641 slide 21「Hylo對同 1」、舊版
        # 「11」）：濃縮句以 1–3 位裸整數收尾、原文緊接著還有詞（「1個」、
        # 「11筆」），等於把量詞／單位切掉只留數字殘字。小數（1.09）、
        # 千分位（47,795）、年份（2024）不算：其前一位是「.」「,」或
        # 位數超過 3。完整數字 token（「986萬美元」）以單位收尾，也不算。
        trailing = re.search(r"(\d+)$", compact_line)
        if (
            trailing
            and len(trailing.group(1)) <= 3
            and (
                trailing.start() == 0
                or (
                    not (
                        compact_line[trailing.start() - 1].isascii()
                        and compact_line[trailing.start() - 1].isalnum()
                    )
                    and compact_line[trailing.start() - 1] not in ",."
                )
            )
            and len(compact_line) < len(compact_source)
            and compact_source[len(compact_line)].isalnum()
        ):
            issues.append(
                f"句尾數字殘缺：{line!r} 以裸數字 {trailing.group(1)!r} 收尾，"
                f"原文緊接著還有 {compact_source[len(compact_line)]!r}"
                f"（原文 {source!r}）"
            )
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
    if "chart_spotlight" in value:
        return "chart"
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


def split_continuation_layout(original_layout, chunk_items):
    """為拆分出的（續）頁選一個與原頁不同 episode 分支的版型。

    拆分只切時間軸不改畫面時，（續）頁看起來與原頁一模一樣（同一深色底＋
    同一卡片，只換一行引言），像素差幾乎為 0、主題持有看起來也沒變——
    run 49108840641 的 29 場就是這樣：每頁 ≤30 秒達標，但主題持有仍是
    34–64 秒、近靜止 135 秒。續頁必須換版型，畫面才真的換一張。

    候選順序（只用本 chunk 已有的口播短句，不捏造內容）：
    - chunk 有 ≥2 個可當指標的數字 → metric_cards（多張數據卡）；
    - 否則 → news_highlight（雙框證據卡：核心證據＋可核對資料）；
    - 原頁已經是 news_highlight 且 chunk 沒有數字 → quote_impact。
    挑第一個分支與原頁不同的；都相同時回傳 news_highlight（渲染迴圈
    的 resolve_episode_branch 會再依內容調整，不硬湊）。
    """
    original_branch = episode_branch_for_layout(original_layout)
    texts = [str(item.get("text") or "") for item in (chunk_items or []) if isinstance(item, dict)]
    number_count = sum(1 for text in texts if _metric_number_token_loose(text))
    candidates = []
    if original_branch == "chart":
        # 圖表頁續頁先引言卡（數據句要點）：metric 續頁常與下一原頁的
        # metric 版型連鎖同分支（第七輪實測 row8→9→10 evidence 連續）。
        candidates.append("quote_impact")
    if number_count >= 2:
        candidates.append("metric_cards")
    elif number_count == 1:
        candidates.append("metric_spotlight")
    joined = " ".join(texts)
    if re.search(r"時間線|歷程|演進|此前|隨後|下週|本週|今天|明天|昨天|下個月|本月", joined):
        candidates.append("timeline")
    if re.search(r"流程|第一步|第二步|如何運作", joined):
        candidates.append("process_flow")
    # quote 在 news 之前：證據卡已是第六輪空框大宗，續頁優先引言卡
    # （已補數據句要點），news 只作最後備選。
    candidates.append("quote_impact")
    candidates.append("news_highlight")
    for candidate in candidates:
        if episode_branch_for_layout(candidate) != original_branch:
            return candidate
    return "news_highlight"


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
    if branch == "chart":
        # 圖表頁的畫面是數據圖本身（續頁已輪替不同圖），不因相鄰同分支
        # 改成文字版型——改了 layout 圖表仍上屏，只會讓 audit 說謊。
        return layout, branch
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

    預算（Daily 驗收第 9 項）：每頁內文必須符合 Plan 層文案預算
    （media/card_text_budget.validate_split_page）：續頁標題含「（續）」
    不得超過 48 字；內文不得超出行數預算；孤數字片段（「7月」只剩「7」）
    改用口播原文，不得以光禿數字上屏。
    """
    from media.card_text_budget import (
        TITLE_MAX_CHARS,
        is_lone_number_text,
        validate_split_page,
    )

    def _fit_page_items(items, limit, *, page_title=""):
        """選出符合預算的頁面片段：孤數字改用口播原文，超長從後面刪。"""
        chosen = sample_items(items, limit)
        fixed = []
        for item in chosen:
            text = str(item.get("text") or "")
            if is_lone_number_text(text):
                raw = str(item.get("raw_text") or "").strip(" ，、；：。！？")
                replacement = _truncate_at_token_boundary(raw, 40) or text
                fixed.append({**item, "text": replacement})
            else:
                fixed.append(item)
        while len(fixed) > 1:
            body = "\n".join(str(item.get("text") or "") for item in fixed)
            if not validate_split_page(page_title, body):
                break
            fixed.pop()
        return fixed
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
    # 安全網：沒走 fill_slide_bodies_from_narration 的 slides 也要有圖表
    # 指派（冪等；已有 chart 的頁只會被重新確認）。
    assign_daily_data_charts(slides)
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
        # 原頁「實際渲染」版型：slide["layout"] 常為空，renderer 以語意
        # 版型渲染；split 若拿空字串判斷分支（quote），續頁會選到與原頁
        # 實際渲染相同的 news_highlight，連拆 3 頁全同版型。比照
        # main_renderer 的解析順序算出原頁版型，續頁再逐頁與前一頁輪替。
        # 語意版型以原頁完整內文判斷（renderer 看的是整頁 body）：
        # 只看第一 chunk 會把整頁 news_highlight 誤判 quote_impact，
        # 續頁又選回 news_highlight 與原頁同分支。
        first_chunk_body = str(slide.get("body") or "") or "\n".join(
            str(item.get("text") or "")
            for item in (chunked[0] if chunked else [])
        )
        semantic_layout = assign_daily_layout(
            {"title": title, "body": first_chunk_body,
             "chart": slide.get("chart") or "",
             "role": slide.get("role", "")},
            index,
        )
        prev_page_layout = str(
            slide.get("layout") or slide.get("layout_type") or ""
        ).strip() or semantic_layout
        if prev_page_layout in {
                "impact_quote", "quote_impact", "quote", "hero", "summary",
        } and semantic_layout != "quote_impact":
            prev_page_layout = semantic_layout
        for page_number, (chunk_start, chunk_end) in enumerate(
            zip(boundaries[:-1], boundaries[1:])
        ):
            chunk_items = chunked[page_number]
            if page_number == 0:
                page = dict(slide)
                if chunk_items:
                    # 引言頁也取最多 3 行數據句（與 fill 一致）：只取 1 行
                    # 就是「標題＋單行引言」的空框，拆分也救不了。
                    # _fit_page_items 會逐項驗證預算、超長從後面刪，預算仍守得住。
                    limit = 3 if is_quote else 4
                    chosen = _fit_page_items(chunk_items, limit, page_title=title)
                    page["body"] = "\n".join(str(item.get("text") or "") for item in chosen)
                    page["_body_timeline"] = chosen
            else:
                page = dict(slide)
                # 續頁標題含「（續）」不得超過 48 字（原生標題列上限）：
                # 過長先在詞邊界縮短原標題，絕不讓「（續）」被靜靜切掉。
                continued_title = f"{title}（續）" if title else "（續）"
                if len(continued_title) > TITLE_MAX_CHARS:
                    continued_title = (
                        _truncate_at_token_boundary(title, TITLE_MAX_CHARS - 3) + "（續）"
                    )
                page["title"] = continued_title
                # 引言續頁取 3 句數據句（第五輪空框修復：引言卡要放數據才不空）；
                # _fit_page_items 會逐項驗證預算、超長從後面刪，預算仍守得住。
                limit = 3 if is_quote else 4
                chosen = _fit_page_items(chunk_items, limit, page_title=continued_title) if chunk_items else []
                if not chosen and timed:
                    chosen = _fit_page_items([timed[0][1]], 1, page_title=continued_title)
                page["body"] = "\n".join(str(item.get("text") or "") for item in chosen)
                page["_body_timeline"] = chosen
                page["_narration_text"] = " ".join(str(item.get("text") or "") for item in chosen)
                # （續）頁強制換版型（第五輪）：只切時間軸不換畫面時，續頁
                # 與原頁像素幾乎相同，近靜止時段與主題持有都不會下降。
                # 版型由本 chunk 的口播短句決定（數字→多卡、否則雙框證據卡），
                # main_renderer 會尊重 _split_visual_variant，不再依內容
                # 重新推導回同一版型。
                continuation = split_continuation_layout(
                    prev_page_layout, chosen
                )
                prev_page_layout = continuation
                page["layout"] = continuation
                page["layout_type"] = continuation
                page["_layout_type_explicit"] = True
                page["_split_visual_variant"] = continuation
                # 圖表頁的續頁不連放同一張圖（第七輪）：清掉繼承的
                # chart／chart_path／visual_type，續頁走內容版型
                # （數據卡／證據卡已補真內容），原頁圖表已上屏。
                if slide.get("chart") or slide.get("chart_path"):
                    page.pop("chart_path", None)
                    page.pop("chart_spec", None)
                    page["chart"] = None
                    if page.get("visual_type") == "chart":
                        page["visual_type"] = "broll"
                    page.pop("_data_chart_assigned", None)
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


























