"""語意數字抽取：從中文旁白句抽出帶標籤的數字。

鐵則（前車之鑑：BTC +0.39% 被寫成 ETH 的 +0.98%）：
- 每個數字必須帶 kind（價格／漲跌幅／金額／指數／票數…）與 asset 歸屬，
  模板／圖表只能按標籤使用，不得從裸數字反推語意。
- 歸屬不確定就填 asset=None、confidence 降低，絕不猜。
- 抽不到就不回傳，絕不編數字。

純規則、無外部呼叫，可解釋可測試。中文數據數字（七點八億美元、
百分之六十點七、五萬零七百美元）先由 _arabize_chinese_numbers
保守轉阿拉伯再抽取（2026-12-16 晚間日報全中文數字導致 23 幕
numbers 全空、簡報退化全照片的根因）；慣用語（一條一條、兩邊、
第一個圈、信心六成）不轉。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# kind 常數
KIND_PRICE_USD = "price_usd"          # 單價（47,995 美元）
KIND_DATE_PRICE = "date_price"        # 綁定時間點的價格（歷史高點 126,000 美元）
KIND_PERCENT_CHANGE = "percent_change"  # 漲跌幅（+0.39% / -0.51%）
KIND_PERCENT_SHARE = "percent_share"  # 佔比／市占（不是漲跌）
KIND_PERCENT_POINT = "percent_point"  # 個百分點
KIND_AMOUNT_USD = "amount_usd"        # 金額（超過 100 億美元）
KIND_INDEX = "index_value"            # 指數（恐懼貪婪指數 7、RSI 62）
KIND_VOTE = "vote"                    # 票數（82 票對 14 票）
KIND_COUNT = "count"                  # 數量（85.3 萬枚、3 萬人）
KIND_MULTIPLE = "multiple"            # 倍數（3 倍）

DISPLAY_KINDS = {
    KIND_PRICE_USD, KIND_DATE_PRICE, KIND_PERCENT_CHANGE, KIND_PERCENT_SHARE,
    KIND_PERCENT_POINT, KIND_AMOUNT_USD, KIND_INDEX, KIND_VOTE, KIND_COUNT,
    KIND_MULTIPLE,
}

# 資產別名 -> 標準代號。長別名優先比對，避免「以太」吃掉「以太幣」等問題。
ASSET_ALIASES: dict[str, tuple[str, ...]] = {
    "BTC": ("比特幣", "Bitcoin", "BTC"),
    "ETH": ("以太幣", "以太坊", "Ethereum", "ETH"),
    "SOL": ("Solana", "索拉納", "SOL"),
    "XRP": ("瑞波幣", "XRP"),
    "DOGE": ("狗狗幣", "Dogecoin", "DOGE"),
    "ADA": ("艾達幣", "Cardano", "ADA"),
    "BNB": ("幣安幣", "BNB"),
    "USDT": ("泰達幣", "USDT"),
    "USDC": ("USDC",),
    "GOLD": ("黃金", "金價"),
}
ASSET_ZH = {
    "BTC": "比特幣", "ETH": "以太幣", "SOL": "Solana", "XRP": "XRP",
    "DOGE": "狗狗幣", "ADA": "ADA", "BNB": "BNB", "USDT": "USDT",
    "USDC": "USDC", "GOLD": "黃金",
}

_FULLWIDTH = str.maketrans({
    **{chr(0xFF10 + i): str(i) for i in range(10)},
    "，": ",", "．": ".", "％": "%", "＋": "+", "－": "-", "：": ":",
    "（": "(", "）": ")", "＄": "$",
})

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_MULT = {"兆": 1e12, "億": 1e8, "萬": 1e4}
_QUALIFIERS = ("超過", "逾", "高達", "至少", "將近", "接近", "近", "約", "不到", "低於", "不足")
_UP_WORDS = ("上漲", "漲幅", "漲", "回升", "攀升", "走高", "上揚", "反彈", "激增", "增加", "成長", "增長", "上升", "月增", "年增")
_DOWN_WORDS = ("下跌", "跌幅", "跌", "回落", "走低", "下滑", "下挫", "重挫", "減少", "下降", "萎縮", "月減", "年減", "少了")
_SHARE_WORDS = ("占比", "佔比", "市占", "比例", "佔", "占")
_VOLUME_WORDS = ("成交量", "交易量", "成交額", "交易額")
_FLOW_WORDS = ("流入", "流出", "淨流入", "淨流出", "買入", "賣出", "申購", "贖回")
_PRICE_CTX = ("均價", "價格", "報價", "現價", "市價", "單價", "每枚", "成本價",
              "進場價", "買入價", "賣出價", "站上", "站回", "跌破", "突破",
              "守住", "來到", "報", "高點", "低點")
_AMOUNT_CTX = ("金額", "買入", "賣出", "流入", "流出", "清算", "爆倉", "融資",
               "募資", "投資", "支出", "收入", "市值", "成交額", "規模",
               "資金", "罰款", "賠償", "損失", "獲利", "虧損", "持有", "增持",
               "減持", "拋售", "購入", "售出", "價值", "總額", "撥款", "預算")
_PERIOD_PATTERNS = (
    ("24h", ("24小時", "24 小時", "24H", "24h", "單日", "一天內", "日內")),
    ("weekly", ("本週", "上週", "一週", "近一週", "週漲", "週跌", "七天", "7天")),
    ("monthly", ("本月", "上月", "一個月", "近一個月", "月漲", "月跌", "30天", "三十天")),
    ("ytd", ("今年以來", "年初至今", "今年", "YTD")),
    ("last_year", ("去年",)),
    ("intraday", ("盤中", "盤前", "盤後")),
)


@dataclass
class SemanticNumber:
    kind: str
    value: float
    unit: str
    label_zh: str
    asset: str | None
    period: str | None
    raw: str
    confidence: float
    start: int = 0
    end: int = 0
    qualifier: str | None = None   # 超過／近／約…
    subject: str | None = None     # percent 的主體：price/volume/flow/share/unknown
    context_zh: str = ""           # 指數名等顯示用上下文（恐懼貪婪指數）

    def to_dict(self) -> dict:
        from dataclasses import asdict
        return asdict(self)


def _normalize(text: str) -> str:
    """全形轉半形（1:1 字元對應，span 仍對齊原文）。"""
    return text.translate(_FULLWIDTH)

_CN_DIGIT = {"零": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4,
             "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_CHARS = "零一二兩三四五六七八九十百千萬億"


def _cn_to_num(s: str) -> float:
    """中文數字轉值：六十點七->60.7、五萬零七百->50700、二百九十四->294。"""
    if "點" in s:
        a, b = s.split("點", 1)
        intpart = _cn_to_num(a) if a else 0
        frac = "".join(str(_CN_DIGIT[c]) for c in b if c in _CN_DIGIT)
        return float(f"{int(intpart)}.{frac or '0'}")
    total = section = 0.0
    num = None
    for c in s:
        if c in _CN_DIGIT:
            num = _CN_DIGIT[c]
        elif c in ("十", "百", "千"):
            section += (num if num is not None else 1) * \
                {"十": 10, "百": 100, "千": 1000}[c]
            num = None
        elif c in ("萬", "億"):
            section = (section + (num or 0)) * (10000 if c == "萬" else 10**8)
            total += section
            section = 0.0
            num = None
    return total + section + (num or 0)


def _cn_fmt(v: float) -> str:
    return str(int(v)) if float(v) == int(v) else "%g" % v


def _arabize_chinese_numbers(text: str) -> str:
    """只轉「數據語境」的中文數字，慣用語不動。

    轉：百分之六十點七->60.7%、六成比特幣->60%比特幣（佔比語境）、
    七點八億->7.8億、五萬零七百美元->50700美元、四萬六千六百顆
    ->46600顆、二百九十四萬顆->294萬顆（保留萬/億倍率詞給既有
    pattern）、指數今天在五->指數今天在5、MVRV約零點八七->0.87。
    不轉：一條一條、兩邊、第一個圈、信心六成、十一年、九點半。
    """
    text = re.sub(
        rf"百分之([{_CN_CHARS}]+(?:點[零一二三四五六七八九]+)?)",
        lambda m: _cn_fmt(_cn_to_num(m.group(1))) + "%", text)
    text = re.sub(
        r"([一二三四五六七八九])成(?=比特幣|供應|的|裡|人|幣)",
        lambda m: str(_CN_DIGIT[m.group(1)] * 10) + "%", text)
    text = re.sub(
        rf"(MVRV\s*約?)([{_CN_CHARS}]*點[零一二三四五六七八九]+)",
        lambda m: m.group(1) + _cn_fmt(_cn_to_num(m.group(2))), text)
    text = re.sub(
        rf"([{_CN_CHARS}]*點[零一二三四五六七八九]+)(?=[億萬兆美元顆枚%個])",
        lambda m: _cn_fmt(_cn_to_num(m.group(1))), text)

    def _repl_int(m):
        s = m.group(1)
        if s.endswith(("萬", "億")) and len(s) > 1:
            return _cn_fmt(_cn_to_num(s[:-1])) + s[-1]
        return _cn_fmt(_cn_to_num(s))

    text = re.sub(rf"([{_CN_CHARS}]{{2,}})(?=(?:美元|顆|枚))",
                  _repl_int, text)
    text = re.sub(
        rf"([{_CN_CHARS}]{{2,}}?)([億萬])(?=美元|顆|枚|，|。|、| )",
        lambda m: _cn_fmt(_cn_to_num(m.group(1))) + m.group(2), text)
    text = re.sub(
        r"(指數(?:今天|目前)?(?:在|為|來到|降至|升至|只有|僅|剩))"
        r"([零一二三四五六七八九])",
        lambda m: m.group(1) + str(_CN_DIGIT[m.group(2)]), text)
    return text


def asset_mentions(text: str) -> list[tuple[int, int, str]]:
    """回傳 [(start, end, asset)]，長別名優先、不重疊。"""
    norm = _normalize(text)
    hits: list[tuple[int, int, str]] = []
    aliases = sorted(
        ((alias, asset) for asset, names in ASSET_ALIASES.items() for alias in names),
        key=lambda pair: -len(pair[0]),
    )
    occupied: list[tuple[int, int]] = []
    for alias, asset in aliases:
        flags = re.IGNORECASE if alias.isascii() else 0
        pattern = rf"(?<![A-Za-z]){re.escape(alias)}(?![A-Za-z])" if alias.isascii() else re.escape(alias)
        for m in re.finditer(pattern, norm, flags):
            if any(m.start() < e and s < m.end() for s, e in occupied):
                continue
            occupied.append((m.start(), m.end()))
            hits.append((m.start(), m.end(), asset))
    return sorted(hits)


def _attribute_asset(text: str, start: int, end: int,
                     mentions: list[tuple[int, int, str]]) -> str | None:
    """依距離歸屬資產；不確定回 None，絕不猜。

    規則：同子句（。； 之間）內，取距離最近的資產提及；前置提及
    （比特幣…47,995美元）優先於後置（47,995美元的比特幣需很近）。
    「比特幣、以太幣分別漲0.39%、0.98%」這類分別列舉無法可靠對應，
    一律回 None。
    """
    clause_start = max(text.rfind(c, 0, start) for c in "。；;！？\n") + 1
    clause_end_candidates = [text.find(c, end) for c in "。；;！？\n"]
    clause_end = min([c for c in clause_end_candidates if c != -1], default=len(text))
    clause = text[clause_start:clause_end]
    in_clause = [m for m in mentions if clause_start <= m[0] and m[1] <= clause_end]
    if "分別" in clause and len({m[2] for m in in_clause}) >= 2:
        return None
    scored: list[tuple[float, str]] = []
    for m_start, m_end, asset in in_clause:
        if m_end <= start:
            dist = start - m_end
            if dist <= 60:
                scored.append((float(dist), asset))
        elif m_start >= end:
            # 後置資產只接受句法連結（47,995美元的比特幣／85.3萬枚比特幣）；
            # 「漲0.39%，以太幣…」中間有逗號，後面的資產屬於下一個子句，
            # 絕不可把前一個數字歸給它（BTC/ETH 混淆的前車之鑑）。
            between = text[end:m_start]
            if len(between) <= 4 and re.fullmatch(r"[的是為:：]{0,3}", between):
                scored.append((len(between) * 2 + 5.0, asset))
    if not scored:
        return None
    scored.sort()
    if len(scored) > 1 and scored[1][1] != scored[0][1] and scored[1][0] - scored[0][0] < 3:
        return None  # 兩個資產幾乎等距，歸屬不明
    return scored[0][1]


def _period_near(text: str, start: int, end: int) -> str | None:
    """取距離數字最近的期間詞（避免同句前段的 24小時 蓋掉後段的本週）。"""
    lo, hi = max(0, start - 25), end + 12
    window = text[lo:hi]
    best: tuple[int, str] | None = None
    for period, words in _PERIOD_PATTERNS:
        for word in words:
            idx = window.find(word)
            while idx != -1:
                word_start, word_end = lo + idx, lo + idx + len(word)
                dist = (start - word_end) if word_end <= start else \
                    (word_start - end) if word_start >= end else 0
                if best is None or dist < best[0]:
                    best = (dist, period)
                idx = window.find(word, idx + 1)
    return best[1] if best else None


def _qualifier_before(text: str, start: int) -> str | None:
    window = text[max(0, start - 4):start]
    for q in _QUALIFIERS:
        if window.endswith(q):
            return q
    return None


def _amount_context(text: str, start: int, end: int) -> str:
    """金額數字的項目名（圖表標籤）：只看數字所在子句的局部語境。

    2026-12-17 日報缺陷：標籤退回整段關鍵字，5,900 萬買盤被標成
    「淨流出」、穩定幣供給兩條都標「金額」。局部語境找不到項目名
    就回空字串，由上層降級，絕不拿整段其他數字的語意來標。
    """
    clause_start = max(text.rfind(c, 0, start) for c in "。；;！？\n") + 1
    before = text[max(clause_start, start - 48):start]
    after = text[end:end + 14]
    wide = text[max(clause_start, start - 80):end + 14]
    if "買盤" in after[:8] or "買盤" in before[-8:]:
        return "買盤"
    if any(w in before for w in ("回升到", "回升至", "回升到約")):
        return "回升後供給" if "穩定幣" in wide else "回升後金額"
    # 錢包搬移不是淨流出/持有（2026-12-22 整片審計：老錢包分到
    # 20 個新地址被標「以太幣淨流出」、搬了 3,901 顆被標「持有」）。
    if any(w in wide for w in ("搬移", "搬了", "搬到", "分到",
                               "新地址", "轉移")) and "ETF" not in wide:
        return "錢包搬移金額"
    if "總供給" in before or "供給" in before[-20:]:
        return "穩定幣供給" if "穩定幣" in wide else "總供給"
    for word, label in (("淨流出", "淨流出"), ("流出", "流出"),
                        ("淨流入", "淨流入"), ("流入", "流入")):
        if word in before or word in after[:8]:
            return f"ETF{label}" if "ETF" in wide else label
    if any(w in before for w in ("買進", "買了", "購入", "增持")):
        return "買進金額"
    if any(w in before for w in ("賣出", "拋售", "減持")):
        return "賣出金額"
    for word, label in (("清算", "清算金額"), ("爆倉", "爆倉金額"),
                        ("募資", "募資金額"), ("債券", "債券金額"),
                        ("總市值", "總市值"), ("市值", "市值"),
                        ("損失", "損失金額"), ("收入", "收入"),
                        ("收益", "收益"), ("持有", "持有金額"),
                        ("未抵押", "未抵押資產"), ("成交額", "成交額")):
        if word in before:
            return label
    return ""



# 意義標籤（Mo 2026-12-18）：圖卡每行必須是「意義＋數字」——是什麼錢、
# 誰的、哪段時間。只寫資產名＋數字（BTC 2.816億／1.379億）觀眾無法
# 解讀。意義只從數字所在子句抽（主體＋動作＋期間），抽不到回空字串，
# 上層不上卡，絕不拿泛用詞（金額／數量／市值）充數。
_SUBJECTS = ("比特幣選擇權", "美國現貨比特幣ETF", "現貨比特幣ETF", "比特幣ETF", "以太幣ETF",
             "富達", "貝萊德", "灰度", "ARK", "Bitwise", "Deribit",
             "OKX", "Bybit", "幣安", "Strategy", "交易所", "大戶", "巨鯨",
             "機構", "散戶", "穩定幣", "泰達幣", "以太幣", "比特幣",
             "聯準會", "歐洲央行", "英國央行", "日本央行", "美國政府",
             "上市公司", "礦工", "長期持有者", "短期持有者")
_ACTIONS = (("淨流出", "淨流出"), ("淨流入", "淨流入"), ("流出", "流出"),
            ("流入", "流入"), ("搬走", "搬移"), ("提領", "提領"),
            ("加了", "增持"), ("增持", "增持"), ("買進", "買進"),
            ("買入", "買進"), ("賣出", "賣出"), ("拋售", "拋售"),
            ("搬移", "搬移"), ("搬了", "搬移"), ("轉移", "搬移"),
            ("清算", "清算"), ("爆倉", "爆倉"), ("差距拉開到", "差距"),
            ("差距", "差距"), ("總市值", "總市值"), ("市值", "市值"),
            ("供給", "供給"), ("持有", "持有"), ("募資", "募資"),
            ("募了", "募資"), ("賣股票募", "募資"), ("買回", "買回優先股"),
            ("損失", "損失"), ("成交額", "成交額"), ("買盤", "買盤"), ("撤了", "流出"), ("鎖倉", "鎖倉"),
            ("選擇權到期", "選擇權到期"), ("偷走", "被偷損失"),
            ("還剩", "池中剩餘"), ("到期", "到期金額"))
_SPANS = (("五天合計", "五天合計"), ("連續第五天", "連五天"),
          ("連五天", "連五天"), ("五天", "五天"), ("一週", "一週"),
          ("單日", "單日"), ("24小時", "24小時"), ("七天", "七天"),
          ("30天", "30天"), ("今年以來", "今年以來"))


def meaning_context(text: str, start: int, end: int, kind: str,
                    asset: str | None) -> str:
    """從數字所在子句組意義標籤；抽不到回 ''（上層不上卡）。"""
    clause_start = max(text.rfind(c, 0, start) for c in "。；;！？\n") + 1
    # 子句再切逗號：主體/動作只看數字前同一逗號段，避免前段主體串台；
    # 但「五天合計10.59億」前段的 ETF 主體在前一逗號段，需回看全句。
    seg_start = max(clause_start,
                    max(text.rfind(c, clause_start, start) for c in "，、") + 1)
    seg = text[seg_start:start]
    clause = text[clause_start:start]
    after = text[end:end + 10]
    asset_zh = ASSET_ZH.get(asset, "") if asset else ""

    if kind == KIND_INDEX:
        return ""
    if kind in (KIND_PRICE_USD, KIND_DATE_PRICE):
        return f"{asset_zh}價格" if asset_zh else ""
    if kind == KIND_PERCENT_CHANGE:
        # 資金費率不是漲跌幅：標籤必須講明是費率，否則畫面會把
        # -0.01% 誤讀成跌幅/指數（2026-12-22 日報根因）。
        if "資金費率" in seg or "資金費率" in clause:
            return f"{asset_zh}資金費率" if asset_zh else "資金費率"
        if any(w in seg or w in clause for w in
               ("PCE", "個人消費支出物價指數", "核心通膨", "通膨")):
            # 資料月份取數字前最後一個月份：「12月23日公布，11月
            # 個人消費支出物價指數年增3.8%」公布月在前、資料月在後，
            # 取第一個會誤標成12月PCE（2026-12-24 日報 scene26）。
            months = re.findall(r"(\d{1,2})月", clause)
            month = f"{int(months[-1])}月" if months else ""
            # 核心只看數字所在子段：「整體年增3.8%，核心年增3.4%」
            # 第一個數字不得被後段核心串台。
            core = "核心" if "核心" in seg else ""
            span = "月增" if "月增" in seg else "年增" if "年增" in seg else "增幅"
            return f"{month}{core}PCE{span}"
        if not asset_zh:
            return ""
        span = next((lab for w, lab in _SPANS if w in seg or w in clause), "")
        direction = "漲幅" if not any(w in seg for w in _DOWN_WORDS) else "跌幅"
        return f"{asset_zh}{span}{direction}"
    if kind == KIND_PERCENT_SHARE:
        subj = next((x for x in _SUBJECTS if x in seg), "")
        if subj:
            return f"{subj}佔比"
        return f"{asset_zh}佔比" if asset_zh else "佔比"
    if kind == KIND_PERCENT_POINT:
        subj = next((x for x in _SUBJECTS if x in seg), "")
        return f"{subj}利率變化" if subj else "利率變化"

    # 金額／數量：主體（最近者）＋期間＋動作
    subject = ""
    best_key = (-1, 0)
    for cand in _SUBJECTS:
        pos = seg.rfind(cand)
        key = (pos + len(cand), len(cand)) if pos >= 0 else (-1, 0)
        if key > best_key:
            best_key, subject = key, cand
    if not subject:  # 回看全句（如五天合計的主體在前段 ETF）
        for cand in _SUBJECTS:
            pos = clause.rfind(cand)
            key = (pos + len(cand), len(cand)) if pos >= 0 else (-1, 0)
            if key > best_key:
                best_key, subject = key, cand
    action = next((lab for w, lab in _ACTIONS if w in seg), "")
    # 「交易所搬走」是交易所淨流出；一般錢包搬走只是搬移，
    # 不得誤標淨流出（2026-12-22 審計）。
    if action == "搬移" and "搬走" in seg and subject == "交易所":
        action = "淨流出"
    if not action and "買盤" in after[:6]:
        action = "買盤"
    # 數字後才講用途（3.283億拿去買回自家優先股，2026-12-24
    # preview 兩柱無標籤）：後文動作也要認。
    if "空單" in seg:
        action = "空單清算"
    elif "多單" in seg and "清算" in clause:
        action = "多單清算"
    elif "全市場清算" in seg or "全市場清算" in clause:
        action = "全市場清算"
    if "買回" in after and "優先股" in text[end:end + 16]:
        action = "買回優先股"
    elif not action and "買比特幣" in text[end:end + 12]:
        action = "買比特幣"
    span = "" if action in ("市值", "總市值", "供給", "持有") else \
        next((lab for w, lab in _SPANS if w in seg), "")
    date_m = re.search(r"(\d{1,2})月(\d{1,2})日", clause)
    subject = subject.replace("美國現貨比特幣ETF", "現貨比特幣ETF")
    if subject in ("富達", "貝萊德", "灰度", "ARK", "Bitwise") and action in ("流出", "流入", "淨流出", "淨流入"):
        subject += "ETF"
    if action == "市值" and subject in ("", "穩定幣"):
        subject = asset_zh or subject
    if action == "差距":
        return "市值差距" if "市值" in clause else "差距"
    if not action:
        # 「泰達幣1,716億美元」主體緊貼數字且同句有市值語境
        if subject and "市值" in clause and seg.rstrip().endswith(subject):
            action = "市值"
        else:
            return ""
    parts = []
    if date_m and span == "單日":
        parts.append(f"{int(date_m.group(1))}/{int(date_m.group(2))}")
    if subject:
        parts.append(subject)
    if span and span not in "".join(parts):
        parts.append(span)
    # 主體與動作重疊去重：「比特幣選擇權」+「選擇權到期」
    # 不得拼成「比特幣選擇權選擇權到期」（2026-12-22 審計）。
    joined = "".join(parts)
    overlap = max((k for k in range(1, min(len(joined), len(action)) + 1)
                   if joined.endswith(action[:k])), default=0)
    parts.append(action[overlap:])
    label = "".join(parts)
    # 只有動作、沒有主體也沒有期間 = 無法解讀（裸「流出」），不上卡
    if label == action and action not in (
            "募資", "買回優先股", "買比特幣", "清算", "爆倉",
            "空單清算", "多單清算", "全市場清算"):
        return ""
    return label


def _fmt(value: float) -> str:
    if value == int(value) and abs(value) < 1e15:
        return f"{int(value):,}"
    s = f"{value:,.4f}".rstrip("0").rstrip(".")
    return s


def _parse_num(s: str) -> float:
    return float(s.replace(",", ""))


@dataclass
class _Candidate:
    priority: int
    number: SemanticNumber


def extract_numbers(text: str) -> list[SemanticNumber]:
    """從一句（或一段）旁白抽出全部語意數字，依出現順序回傳。"""
    if not text:
        return []
    # 中文數據數字先轉阿拉伯（span/raw 以轉換後文字為準，顯示標籤
    # 本來就是阿拉伯數字；資產歸屬也在同一座標系計算）。
    norm = _arabize_chinese_numbers(_normalize(text))
    mentions = asset_mentions(norm)
    candidates: list[_Candidate] = []

    def add(priority: int, num: SemanticNumber) -> None:
        candidates.append(_Candidate(priority, num))

    # 1) 票數：82票對14票 / 82票
    for m in re.finditer(rf"({_NUM})\s*票\s*對\s*({_NUM})\s*票", norm):
        for group in (1, 2):
            value = _parse_num(m.group(group))
            add(1, SemanticNumber(
                kind=KIND_VOTE, value=value, unit="票",
                label_zh=f"{_fmt(value)} 票", asset=None, period=None,
                raw=norm[m.start(group):m.end(group) + 1], confidence=0.95,
                start=m.start(group), end=m.end(group) + 1,
                context_zh="票數"))
    for m in re.finditer(rf"({_NUM})\s*票", norm):
        value = _parse_num(m.group(1))
        add(6, SemanticNumber(
            kind=KIND_VOTE, value=value, unit="票", label_zh=f"{_fmt(value)} 票",
            asset=None, period=None, raw=norm[m.start():m.end()],
            confidence=0.9, start=m.start(), end=m.end(), context_zh="票數"))

    # 2) 指數：恐懼貪婪指數7 / RSI 62 / 指數來到 18,000 點
    index_patterns = [
        # 「指數12月23日是10」：日期夾在標籤與值之間，正則必須先吃掉
        # 日期，否則把「12月」的 12 當指數值（2026-12-24 日報根因）。
        (r"(恐懼貪婪指數|恐慌貪婪指數|恐懼與貪婪指數)\s*(?:今天|目前)?\s*"
         r"(?:\d{1,2}月\d{1,2}日)?\s*"
         rf"(?:是|在|為|來到|降至|升至|只剩|只有|僅剩|僅|剩)?\s*({_NUM})",
         "恐懼貪婪指數", ""),
        (rf"(MVRV)\s*約?\s*({_NUM})", "MVRV", ""),
        (rf"(RSI)\s*(?:為|來到|降至|升至)?\s*({_NUM})", "RSI", ""),
        (rf"(指數)\s*(?:為|來到|降至|升至|報)?\s*({_NUM})\s*點", "指數", "點"),
    ]
    for pattern, name, unit in index_patterns:
        for m in re.finditer(pattern, norm):
            value = _parse_num(m.group(2))
            if name in ("恐懼貪婪指數", "RSI", "MVRV") and not (0 <= value <= 100):
                continue  # 超出合理範圍多半誤抓（年份等），寧缺勿濫
            add(1, SemanticNumber(
                kind=KIND_INDEX, value=value, unit=unit,
                label_zh=f"{name} {_fmt(value)}{unit}",
                asset=_attribute_asset(norm, m.start(2), m.end(2), mentions),
                period=_period_near(norm, m.start(), m.end()),
                raw=norm[m.start():m.end()], confidence=0.95,
                start=m.start(), end=m.end(), context_zh=name))

    # 3) 百分比：漲0.39% / +0.98% / 跌0.51% / 佔比 55% / 0.5個百分點
    for m in re.finditer(rf"([+\-])?\s*({_NUM})\s*(%|個百分點)", norm):
        sign, raw_value, unit = m.group(1), _parse_num(m.group(2)), m.group(3)
        before = norm[max(0, m.start() - 14):m.start()]
        after = norm[m.end():m.end() + 10]  # 「%的比特幣供應量」需 7 字窗
        is_up = any(w in before for w in _UP_WORDS)
        is_down = any(w in before for w in _DOWN_WORDS)
        # 「跌幅收窄」等：方向詞仍在，維持跌的方向標記
        value = raw_value
        if sign == "-" or (is_down and not is_up):
            value = -raw_value
        elif sign == "+" or is_up:
            value = raw_value
        if unit == "個百分點":
            kind, subject, conf = KIND_PERCENT_POINT, "rate", 0.9
            label = f"{_fmt(abs(value))} 個百分點"
        elif any(w in before for w in _SHARE_WORDS) or any(
            w in after for w in ("供應量", "供給量", "供應", "持倉", "部位", "在虧損", "虧損狀態")
        ):
            # 「60.7%的比特幣供應量正在虧損」是佔比不是漲幅（2026-12-16
            # hook stat 誤標 +60.70% 教訓）：% 後接供應量等主體詞即佔比。
            kind, subject, conf = KIND_PERCENT_SHARE, "share", 0.9
            value = raw_value
            label = f"{_fmt(value)}%"
        elif any(w in before for w in _VOLUME_WORDS):
            kind, subject, conf = KIND_PERCENT_CHANGE, "volume", 0.9
            label = f"{value:+.2f}%".replace(".00%", "%") if value == int(value) else f"{value:+g}%"
        elif any(w in before for w in _FLOW_WORDS):
            kind, subject, conf = KIND_PERCENT_CHANGE, "flow", 0.85
            label = f"{value:+g}%"
        elif is_up or is_down or sign:
            kind, subject, conf = KIND_PERCENT_CHANGE, "price", 0.92
            label = f"{value:+g}%"
        else:
            # 無方向詞、無正負號：語意不明，標 unknown 且低信心，
            # 下游不得把它當漲跌幅用。
            kind, subject, conf = KIND_PERCENT_CHANGE, "unknown", 0.45
            label = f"{_fmt(value)}%"
        add(2, SemanticNumber(
            kind=kind, value=value, unit="%" if unit == "%" else unit,
            label_zh=label,
            asset=_attribute_asset(norm, m.start(), m.end(), mentions),
            period=_period_near(norm, m.start(), m.end()),
            raw=norm[m.start():m.end()], confidence=conf,
            start=m.start(), end=m.end(), subject=subject,
            context_zh=meaning_context(norm, m.start(), m.end(), kind,
                _attribute_asset(norm, m.start(), m.end(), mentions))))

    # 4) 美元：價格 vs 金額
    usd_patterns = [
        rf"({_NUM})\s*(兆|億|萬)?\s*(美元|美金|USD)",
        rf"\$\s*({_NUM})\s*(兆|億|萬)?",
        # 省略「美元」的億/兆金額（多單占約2.27億）：本頻道語境億
        # 幾乎都是美元金額；與美元版重疊時去重疊保留先占者。
        rf"({_NUM})\s*(兆|億)(?![美元顆枚人])",
    ]
    for pattern in usd_patterns:
        for m in re.finditer(pattern, norm):
            base = _parse_num(m.group(1))
            mult_word = m.group(2)
            value = base * _MULT.get(mult_word, 1)
            before = norm[max(0, m.start() - 16):m.start()]
            after = norm[m.end():m.end() + 8]
            qualifier = _qualifier_before(norm, m.start())
            asset = _attribute_asset(norm, m.start(), m.end(), mentions)
            has_price_ctx = any(w in before for w in _PRICE_CTX) or "均價" in after
            has_amount_ctx = any(w in before for w in _AMOUNT_CTX)
            if mult_word:
                kind, conf = KIND_AMOUNT_USD, 0.95
            elif has_price_ctx and not has_amount_ctx:
                kind, conf = KIND_PRICE_USD, 0.95
            elif has_amount_ctx and not has_price_ctx:
                kind, conf = KIND_AMOUNT_USD, 0.9
            elif asset is not None:
                kind, conf = KIND_PRICE_USD, 0.85
            else:
                kind, conf = KIND_AMOUNT_USD, 0.55
            # 綁定時間點的價格（歷史高點／去年…美元）
            if kind == KIND_PRICE_USD and any(
                    w in before for w in ("歷史高點", "歷史低點", "高點", "低點", "去年", "前高", "前低")):
                kind = KIND_DATE_PRICE
            if mult_word:
                label = f"{_fmt(base)} {mult_word}美元"
            else:
                label = f"{_fmt(base)} 美元"
            if qualifier:
                label = f"{qualifier} {label}"
            add(3, SemanticNumber(
                kind=kind, value=value, unit="USD", label_zh=label,
                asset=asset,
                period=_period_near(norm, m.start(), m.end()) if kind == KIND_AMOUNT_USD else None,
                raw=norm[m.start():m.end()], confidence=conf,
                start=m.start(), end=m.end(), qualifier=qualifier,
                context_zh=meaning_context(norm, m.start(), m.end(),
                                           kind, asset)
                if kind == KIND_AMOUNT_USD else
                meaning_context(norm, m.start(), m.end(), kind, asset)))

    # 5) 幣量／數量：85.3萬枚、3萬人、120家公司、5,000個地址
    for m in re.finditer(
            rf"({_NUM})\s*(兆|億|萬)?\s*(枚|顆|人|家公司|家|筆交易|筆|個地址|個錢包|個|台|座)",
            norm):
        base = _parse_num(m.group(1))
        mult_word, unit = m.group(2), m.group(3)
        value = base * _MULT.get(mult_word, 1)
        label = f"{_fmt(base)} {mult_word}{unit}" if mult_word else f"{_fmt(base)} {unit}"
        qualifier = _qualifier_before(norm, m.start())
        if qualifier:
            label = f"{qualifier} {label}"
        add(4, SemanticNumber(
            kind=KIND_COUNT, value=value, unit=unit, label_zh=label,
            asset=_attribute_asset(norm, m.start(), m.end(), mentions),
            period=_period_near(norm, m.start(), m.end()),
            raw=norm[m.start():m.end()], confidence=0.9,
            start=m.start(), end=m.end(), qualifier=qualifier,
            context_zh=meaning_context(
                norm, m.start(), m.end(), KIND_COUNT,
                _attribute_asset(norm, m.start(), m.end(), mentions))))

    # 6) 倍數
    for m in re.finditer(rf"({_NUM})\s*倍", norm):
        value = _parse_num(m.group(1))
        add(5, SemanticNumber(
            kind=KIND_MULTIPLE, value=value, unit="倍",
            label_zh=f"{_fmt(value)} 倍",
            asset=_attribute_asset(norm, m.start(), m.end(), mentions),
            period=None, raw=norm[m.start():m.end()], confidence=0.9,
            start=m.start(), end=m.end()))

    # 去重疊：優先序高（數字小）者先占位，同優先序先出現者先占。
    accepted: list[SemanticNumber] = []
    occupied: list[tuple[int, int]] = []
    for cand in sorted(candidates, key=lambda c: (c.priority, c.number.start)):
        n = cand.number
        if any(n.start < e and s < n.end for s, e in occupied):
            continue
        occupied.append((n.start, n.end))
        accepted.append(n)
    return sorted(accepted, key=lambda n: n.start)


_IMPORTANCE = {
    KIND_INDEX: 5, KIND_PRICE_USD: 5, KIND_DATE_PRICE: 4,
    KIND_PERCENT_CHANGE: 4, KIND_AMOUNT_USD: 4, KIND_VOTE: 3,
    KIND_COUNT: 3, KIND_PERCENT_SHARE: 2, KIND_PERCENT_POINT: 2,
    KIND_MULTIPLE: 2,
}


def primary_numbers(text: str, *, limit: int = 3,
                    min_confidence: float = 0.6) -> list[SemanticNumber]:
    """挑出最值得上屏的數字（最多 limit 個），依重要性排序。

    語意不明（confidence 低）者排除——寧可少秀，不可秀錯。
    """
    nums = [n for n in extract_numbers(text)
            if n.confidence >= min_confidence and n.kind in DISPLAY_KINDS]
    seen: set[tuple[str, float, str | None]] = set()
    unique: list[SemanticNumber] = []
    for n in nums:
        key = (n.kind, n.value, n.asset)
        if key in seen:
            continue
        seen.add(key)
        unique.append(n)
    unique.sort(key=lambda n: (-(_IMPORTANCE.get(n.kind, 0)
                                 + (1 if n.asset else 0)
                                 + n.confidence), n.start))
    return unique[:limit]


def numbers_by_kind(text: str, kind: str) -> list[SemanticNumber]:
    return [n for n in extract_numbers(text) if n.kind == kind]
