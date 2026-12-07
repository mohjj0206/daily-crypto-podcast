"""播報層共用格式、禁忌詞與 SSML。畫面與口播只走這裡，不在各檔各寫一套。"""
import html
import re
from scripts.formatting import (
    format_coin_price,
    format_metric,
    format_mvrv,
    format_usd,
    format_usd_price,
    round_usd,
)

# 增刪平台、媒體與禁忌詞只改這一份。較長的詞要排在前面，避免短詞先切掉長詞。
EXCLUDED_PLATFORMS = [
    "動區動趨",
    "BlockTempo",
    "Cointelegraph",
    "CoinDesk",
    "The Block",
    "Blockcast",
    "Decrypt",
    "Bloomberg",
    "Reuters",
    "區塊客",
    "鏈新聞",
    "彭博",
    "路透",
    "動區",
    "幣安",
    "Binance",
    "Coinbase",
    "Bybit",
    "Bitget",
    "Kraken",
    "Uniswap",
    "火幣",
    "HTX",
    "OKX",
    "HODLer",
    "HODL",
    "AI",
]

EXCLUDED_TERMS = list(EXCLUDED_PLATFORMS)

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

# 男主播唯一名稱為「比特汪」。任何「位元汪／位元犬」等錯誤譯名一律強制修正。
_WRONG_DOG_NAME = re.compile(r"位元[汪犬]")

# B 方案：一般分析接近 1.2x；重要數據與嚴肅風險保留較長閱讀／理解節奏。
# 速度與音高／停頓一起調整，避免只加快語速卻失去角色情緒。
_EMOTION = {
    "excited": {"rate": "120%", "pitch": "+4.0st", "break": "90ms"},
    "serious": {"rate": "104%", "pitch": "-2.8st", "break": "360ms"},
    "data": {"rate": "102%", "pitch": "-0.5st", "break": "310ms"},
    "analytical": {"rate": "120%", "pitch": "+1.2st", "break": "190ms"},
    "debate": {"rate": "112%", "pitch": "+3.4st", "break": "100ms"},
}
_EMOTION_TAG = re.compile(r"\[(excited|serious|data|analytical|debate)\]")
_NUMBER = re.compile(r"\$?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|\$?\d+(?:\.\d+)?%?")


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
         "elliptic curve cryptography, digital signature verification, cryptography research lab"),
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
        r"\d+(?:\.\d+)?\s*(?:%|美元|USD|RSI|倍|點)", context, flags=re.I
    ):
        return "metric_spotlight"
    if chart:
        return "metric_cards"
    return "quote_impact"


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
        body_limit = 3 if is_versus else 4
        if len(remaining_candidates) <= body_limit:
            body_candidates = remaining_candidates
        elif body_limit == 1:
            body_candidates = [remaining_candidates[len(remaining_candidates) // 2]]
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
        slide["body"] = "\n".join(item["text"] for item in body_candidates)
        slide["_body_timeline"] = body_candidates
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

def strip_bracket_tags(text):
    """畫面、字幕與縮圖不得留下 [serious] 這類控制標籤。"""
    return re.sub(r"\[[^\]]*\]", "", str(text or "")).strip()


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
        return backup[:high]
    return "先看結構"


# ── 極簡圖解文案：投影片內文每句不得超過 15 字 ──────────────────────
MAX_SLIDE_LINE = 15
_SLIDE_CLAUSE_SPLIT = re.compile(r"[。！？\n]")
# 常見視覺符號，濃縮時優先保留在短詞前，營造高留白呼吸感。
SLIDE_SYMBOLS = ("🔥", "📈", "📉", "⚡", "🎯", "🧭", "💰", "🐋", "⚖️", "🔍", "⏳", "🚀", "⚠️", "✅", "❓")


def condense_slide_line(text):
    """把一句投影片內文濃縮成 ≤15 字短詞：優先「短詞＋核心數字／對比箭頭」。"""
    cleaned = strip_bracket_tags(sanitize_text(text)).strip(" ，、；：。！？")
    if not cleaned:
        return ""
    clause = next((piece.strip() for piece in _SLIDE_CLAUSE_SPLIT.split(cleaned) if piece.strip()), cleaned)
    candidate = clause or cleaned
    if len(candidate) <= MAX_SLIDE_LINE:
        return candidate
    number = _NUMBER.search(candidate)
    if number:
        token = number.group(0)
        if len(token) <= MAX_SLIDE_LINE:
            head = candidate[: candidate.find(token)].strip(" ，、；：")
            budget = max(0, MAX_SLIDE_LINE - len(token))
            if len(head) > budget:
                # head 太長時在自然斷點切，不硬切出半截詞。
                window = head[: budget + 4]
                cut = max(window.rfind(ch) for ch in "，、；：, ")
                head = window[:cut] if cut >= 4 else window
            head = head.strip(" ，、；：, ")
            combined = f"{head} {token}".strip()
            if combined:
                return combined[: MAX_SLIDE_LINE + 2].strip()
    # 太長又沒有數字：在容差範圍內找最近的標點或空格當自然斷點，
    # 找不到就保留完整子句，寧可略長也不硬切出斷頭句。
    window = candidate[: MAX_SLIDE_LINE + 4]
    cut = max(window.rfind(ch) for ch in "，、；：, ")
    if cut >= 6:
        return window[:cut].strip(" ，、；：, ")
    return candidate.strip(" ，、；：")


def limit_slide_body(body):
    """整頁內文逐句濃縮、去重，確保每句不超過 15 字。"""
    condensed = []
    for line in str(body or "").splitlines():
        piece = condense_slide_line(line)
        if piece and piece not in condensed:
            condensed.append(piece)
    return "\n".join(condensed)


_CN_DIGIT_MAP = {
    "零": "0", "〇": "0", "一": "1", "二": "2", "兩": "2", "三": "3",
    "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9",
}
_CN_NUMBER_CHARS = "零〇一二兩三四五六七八九十百千"


def _chinese_number_to_int(token):
    """將明確的中文數字片段轉為整數；純數字序列保留逐位讀法。"""
    raw = str(token or "")
    if not raw:
        return None
    if all(char in _CN_DIGIT_MAP for char in raw):
        return int("".join(_CN_DIGIT_MAP[char] for char in raw))
    section = 0
    number = 0
    units = {"十": 10, "百": 100, "千": 1000}
    for char in raw:
        if char in _CN_DIGIT_MAP:
            number = int(_CN_DIGIT_MAP[char])
        elif char in units:
            unit = units[char]
            section += (number if number else 1) * unit
            number = 0
        else:
            return None
    return section + number


def normalize_chinese_numerals(text):
    """字幕與簡報中的中文數字轉為阿拉伯數字，避免零點五八七等寫法。"""
    value = str(text or "")
    digit_chars = "零〇一二兩三四五六七八九"

    percent_pattern = re.compile(
        rf"百分之([{_CN_NUMBER_CHARS}]+)(?:點([{digit_chars}]+))?"
    )

    def percent_replacement(match):
        whole = _chinese_number_to_int(match.group(1))
        if whole is None:
            return match.group(0)
        fraction = match.group(2)
        return (
            f"{whole}.{''.join(_CN_DIGIT_MAP[ch] for ch in fraction)}%"
            if fraction else f"{whole}%"
        )

    value = percent_pattern.sub(percent_replacement, value)

    decimal_pattern = re.compile(
        rf"([{_CN_NUMBER_CHARS}]+)點([{digit_chars}]+)"
    )

    def decimal_replacement(match):
        whole = _chinese_number_to_int(match.group(1))
        fraction = "".join(_CN_DIGIT_MAP[ch] for ch in match.group(2))
        return f"{whole}.{fraction}" if whole is not None else match.group(0)

    value = decimal_pattern.sub(decimal_replacement, value)

    unit_pattern = re.compile(
        rf"([{_CN_NUMBER_CHARS}]+)(?=(?:年|月|日|枚|顆|美元|倍|週|周|天|小時|分鐘|秒|個|次|位|項|家|筆|%))"
    )

    def unit_replacement(match):
        number = _chinese_number_to_int(match.group(1))
        return str(number) if number is not None else match.group(0)

    return unit_pattern.sub(unit_replacement, value)


def sanitize_text(text):
    """腳本、字幕、簡報共用的後處理：角色名、禁忌詞、台幣字樣。"""
    cleaned = strip_bracket_tags(text)
    for wrong, right in (
        ("比特王", "比特汪"),
        ("比特旺", "比特汪"),
        ("比特網", "比特汪"),
        ("位元汪", "比特汪"),
        ("位元犬", "比特汪"),
        ("以太貓", "以太喵"),
        ("以太猫", "以太喵"),
    ):
        cleaned = cleaned.replace(wrong, right)
    cleaned = _WRONG_DOG_NAME.sub("比特汪", cleaned)
    cleaned = re.sub(r"\bHODLers?\b", "長期持有者", cleaned, flags=re.I)
    cleaned = re.sub(r"\bHODL\b", "長期持有", cleaned, flags=re.I)
    for term in sorted(EXCLUDED_PLATFORMS, key=len, reverse=True):
        if term.lower() in {"hodl", "hodler", "ai"}:
            continue
        cleaned = re.sub(re.escape(term), "公開資訊", cleaned, flags=re.I)
    cleaned = re.sub(r"(?<![A-Za-z])AI(?![A-Za-z])", "自動化", cleaned)
    cleaned = re.sub(r"(?:新台幣|台幣)", "美元", cleaned)
    cleaned = re.sub(r"NT\$\s*", "$", cleaned)
    cleaned = re.sub(r"\bTWD\b", "USD", cleaned, flags=re.I)
    cleaned = re.sub(r"(公開資訊\s*){2,}", "公開資訊", cleaned)
    cleaned = re.sub(r"第\s*\d+\s*則\s*新聞", "最新消息", cleaned)
    cleaned = re.sub(r"新聞\s*\d+[、：:，]?", "最新消息", cleaned)
    cleaned = re.sub(r"(?:本|這|該)?新聞\s*[一二三四五六七八九十\d]+", "最新消息", cleaned)
    cleaned = normalize_chinese_numerals(cleaned)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def display_text(text):
    return sanitize_text(text)


def infer_emotion(raw):
    """依語意判斷嚴肅、驚喜、質疑或分析語氣。"""
    found = _EMOTION_TAG.findall(raw)
    if found:
        return found[0]
    if re.search(r"下跌|暴跌|回撤|跌破|下殺|風險|謹慎|浮虧|恐慌|走弱|"
                 r"警訊|警告|不代表|未必|尚未|代價|損失|漏洞|攻擊", raw):
        return "serious"
    # 先判斷修辭語氣，再判斷數字；否則帶有數字的反問／突破句會被一律念成數據報告。
    if re.search(r"難道|真的嗎|問題是|可是|但是|反過來|為什麼|憑什麼|"
                 r"質疑|矛盾|反例|究竟|嗎[？?]?$|呢[？?]?$", raw):
        return "debate"
    if re.search(r"上漲|大漲|上攻|突破|站上|強勢|反彈|走強|"
                 r"驚人|令人驚訝|令人震驚|出乎意料|沒想到|難以置信|意外|超出預期|創紀錄|新高|暴增|飆升", raw):
        return "excited"
    # 純數據句才使用 data 語氣，避免數字關鍵詞蓋過句子的情緒與重點。
    if re.search(r"\d+(?:\.\d+)?\s*(?:%|美元|美金|倍|年|月|日|萬|億)?|"
                 r"數據|指標|百分比|均線|市值|成交量|費用率|年化|供給量|流通量", raw):
        return "data"
    return "analytical"


def pronounce_for_tts(text):
    """將百分比與小數轉成明確中文讀法，避免 TTS 吞掉小數尾數或百分號。"""
    s = str(text or "")
    if not s:
        return s

    digits = "零一二三四五六七八九"

    def integer_spoken(value):
        number = int(value)
        if number == 0:
            return "零"
        if number < 10:
            return digits[number]
        if number < 20:
            return "十" + (digits[number % 10] if number % 10 else "")
        if number < 100:
            return digits[number // 10] + "十" + (digits[number % 10] if number % 10 else "")
        if number < 10000:
            units = ("", "十", "百", "千")
            parts = []
            zero_pending = False
            for unit_index in range(3, -1, -1):
                digit = (number // (10 ** unit_index)) % 10
                if digit:
                    if zero_pending:
                        parts.append("零")
                        zero_pending = False
                    parts.append(digits[digit] + units[unit_index])
                elif parts and number % (10 ** unit_index):
                    zero_pending = True
            return "".join(parts)
        return str(number)

    def decimal_spoken(value):
        whole, fraction = value.split(".", 1)
        return integer_spoken(whole) + "點" + "".join(digits[int(ch)] for ch in fraction)

    def percent_spoken(match):
        value = match.group(1).replace(",", "")
        spoken = decimal_spoken(value) if "." in value else integer_spoken(value)
        return "百分之" + spoken

    # Handle the complete percentage first: 46.75% -> 百分之四十六點七五.
    s = re.sub(r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)\s*%", percent_spoken, s)

    def ratio_spoken(match):
        left, right = match.group(1), match.group(2)
        left = decimal_spoken(left) if "." in left else integer_spoken(left)
        right = decimal_spoken(right) if "." in right else integer_spoken(right)
        return f"{left}比{right}"

    s = re.sub(r"(?<!\d)(\d+(?:\.\d+)?)\s*[:：]\s*(\d+(?:\.\d+)?)(?!\d)", ratio_spoken, s)
    s = re.sub(
        r"(?<![\d.])(\d+\.\d+)(?![\d.])",
        lambda match: decimal_spoken(match.group(1)),
        s,
    )
    return s

def build_ssml_inner(text, uniform_audio_rate=False):
    """Build emotion-aware SSML; Daily can leave rate control to audioConfig."""
    raw = str(text or "")
    rendered = []

    def render_clause(clause, explicit_emotion):
        emotion = explicit_emotion or infer_emotion(clause)
        spoken = sanitize_text(clause)
        if not spoken:
            return
        spoken = _NUMBER.sub(
            lambda match: match.group(0).replace(",", "").replace("$", ""), spoken
        )
        spoken = html.escape(spoken, quote=False)
        spoken = re.sub(
            r"(\d{3,}(?:\.\d+)?|\d+\.\d+)",
            r'<break time="160ms"/><emphasis level="moderate"><say-as interpret-as="cardinal">\1</say-as></emphasis>',
            spoken,
        )
        spoken = re.sub(
            r"(關鍵在於|真正重要的是|不能忽略|核心問題|"
            r"但這不代表|反過來看|值得注意的是|最重要的是|"
            r"原因在於|真正的問題|換句話說|需要注意的是)",
            r'<emphasis level="strong">\1</emphasis>',
            spoken,
        )
        # 反問句與疑問句要有可聽見的句尾抬升；仍保留每句統一 1.2x 的速度。
        is_question = bool(re.search(r"(?:嗎|呢|為什麼|難道)[？?]?$|[？?]$", clause.strip()))
        style = _EMOTION[emotion]
        pitch = "+2.0st" if is_question and emotion != "debate" else style["pitch"]
        prosody = (
            f'<prosody pitch="{pitch}">'
            if uniform_audio_rate else
            f'<prosody rate="{style["rate"]}" pitch="{pitch}">'
        )
        spoken = re.sub(r"([，、])", r'\1<break time="110ms"/>', spoken)
        spoken = re.sub(r"([。！？!?])", r'\1<break time="240ms"/>', spoken)
        rendered.append(
            prosody + f'<break time="{style["break"]}"/>{spoken}</prosody>'
        )

    for paragraph in raw.splitlines() or [raw]:
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        active_emotion = None
        # Split at every explicit marker, not only at the beginning of a line.
        # The active marker remains in force until another marker appears.
        segments = _EMOTION_TAG.split(paragraph)
        for index, segment in enumerate(segments):
            if not segment:
                continue
            if index % 2 == 1:
                active_emotion = segment
                continue
            clauses = [
                part for part in re.split(r"(?<=[。！？!?；;])", segment)
                if part.strip()
            ]
            if not clauses and segment.strip():
                clauses = [segment]
            for clause in clauses:
                render_clause(clause, active_emotion)
    return "".join(rendered)


def split_keeping_numbers(segment, limit=20):
    """字幕斷行不得切斷完整數字。"""
    tokens = re.findall(
        r"\$?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|\$?\d+(?:\.\d+)?%?|[A-Za-z]{2,10}|\s+|\S",
        segment,
    )
    lines = []
    current = ""
    for token in tokens:
        if len(token) > limit:
            if current.strip():
                lines.append(current.strip())
            lines.append(token.strip())
            current = ""
            continue
        if current and len(current) + len(token) > limit:
            lines.append(current.strip())
            current = token.lstrip()
        else:
            current += token
    if current.strip():
        lines.append(current.strip())
    return lines or [segment.strip()]
