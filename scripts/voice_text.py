"""Shared Traditional Chinese text normalization, host naming and TTS prosody.

Independent of presentation.py so Daily, Mini Story and Special Topic can reuse
the same speech/text policy without importing slide planning or HTML composition.
"""
import html
import re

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

# 男主播唯一名稱為「比特汪」。任何「位元汪／位元犬」等錯誤譯名一律強制修正。
_WRONG_DOG_NAME = re.compile(r"位元[汪犬]")

# C 方案（2026-12-12，取代 B 方案的統一語速）：全頻道基準語速維持 1.2x，
# 情緒的語速起伏改由逐句 SSML prosody 承擔。SSML rate 是相對於 audioConfig
# 1.2x 基準的相對倍率（有效語速 = 1.2 × rate），不是絕對語速；audioConfig
# 不再依情緒另外加乘，否則興奮句會衝到 1.4x 以上。
# 2026-12-13 壓縮（Mo 09:46 觀眾意見：逐句變調聽起來陰陽怪氣）：
# 舊表音高跨度 8.5st（serious −3.5 → excited +5.0），相鄰句可跳 8.5st、
# 語速 84%→105% 一起跳，人耳聽起來不協調。新表跨度 4.5st、語速跨度 8pt，
# 再加 slew-rate 夾限（相鄰句音高差 ≤3.0st）。≥2.8st 的句間標準差門檻已
# 由自然度判準取代（相鄰跳變 ≤3.0st＋人耳聽感）；壓縮後設計標準差約 1.66st
# 是預期結果，不再追 2.8st。
# 2026-12-13 第三輪（重測男 1.81／女 2.02st，比 B 輪更差）：把 excited
# 拉到 +3.0st、serious 拉到 −2.5st，跨度 5.5st，讓情緒對比聽得出來，
# 但仍在 ±3.0st 相鄰夾限內，不會跳得陰陽怪氣。
# 2026-12-13 第四輪（run 49093969374 驗收：13.6% 相鄰句跳變 >3.0st、
# 最大 8.03st，比第三輪的 10.2% 更差）：第三輪的夾限其實有走到真實
# TTS 路徑——同一份 2026-12-13 劇本走完整路徑（normalize→pronounce→
# 切段→帶種子 SSML）實測 SSML 跳變最大正好 3.00st、0 句超標。問題不在
# 夾限沒生效，而在夾限值本身：SSML pitch 只是基頻偏移，Wavenet 自身
# 的句內起伏（句首句尾升降、強調）還會再疊 ±1–2st；17% 的 SSML 跳變
# 正好卡在 3.0st 邊緣，量測到的窗中位數跳變就衝破 3.0st。跨度越寬、
# 卡在邊緣的句越多，實測超標比例越高。所以本輪反向收緊：跨度 5.5→
# 3.5st、相鄰夾限 3.0→2.0st，給自然起伏留出餘量；情緒對比改由語速
# （92%–100%）與停頓（90–360ms）承擔，音高只做小幅點綴。句間標準差
# 會再下降，這是新自然度準則下的預期結果（std 只作參考，不作 pass/fail）。
# 2026-12-13 第五輪（run 49108840641 驗收：11.8% 相鄰句跳變 >3.0st、
# 最大 7.77st）：用真實音訊＋真實劇本定位落差來源後，SSML 側只修兩件
# 它真正失控的事——連續同向爬升的三句樓梯（結尾兩處跨度 3.5st）與
# Shorts 未傳種子。實測超標的主因是量測窗混音（38/45 超標對橫跨對話
# 邊界、窗內混了男女兩把聲音）與中文聲調起伏（單一 SSML 音高內漂移可達
# 4.03st），SSML 夾限改 1.0st 的反事實量測只降到 42/382、最大 7.75st，
# 所以不全域收緊、不動夾限值；夾限值與情緒表跨度維持第四輪的 2.0st／3.5st。
# 2026-12-14 Mo 否決語速太慢、語音平淡：舊表 rate 全部 <=100%（情緒只
# 放慢不加速）、pitch 標準差僅 0.64st。新表重新置中拉開，興奮/辯論加速
# 抬高、嚴肅/數據放慢壓低；相鄰夾限（<=2.0st）與三句煞車不動，
# 實測相鄰 <=3.0st 預算完整保留。
_EMOTION = {
    "excited": {"rate": "106%", "pitch": "+2.5st", "break": "70ms"},
    "serious": {"rate": "94%", "pitch": "-2.0st", "break": "220ms"},
    "data": {"rate": "96%", "pitch": "-1.0st", "break": "190ms"},
    "analytical": {"rate": "101%", "pitch": "+0.5st", "break": "110ms"},
    "debate": {"rate": "104%", "pitch": "+1.8st", "break": "80ms"},
}
# 相鄰句音高最大跳變（半音）：超過就夾限，讓聲音用滑的、不會用跳的。
# 2.0st 是 SSML 側的預算，不是驗收門檻——驗收門檻仍是實測相鄰句 ≤3.0st；
# 留 1.0st 給 Wavenet 自身起伏，否則 SSML 步步卡在 3.0st 邊緣時實測必超標。
MAX_ADJACENT_PITCH_JUMP_ST = 2.0
# 三句動量煞車（2026-12-13 第五輪）：任連續三句子句的音高跨度不得超過
# 2.5st。逐句夾限只擋單步，擋不住連續同向爬升——真實 2026-12-13 劇本的
# 結尾連走 −1.5→+0.5→+2.0、+2.0→0.0→−1.5，兩處三句跨度都是 3.5st，
# 等於幾秒內走完整個情緒音高表，正是 Mo 說的陰陽怪氣式大起大落。
# 煞車只在連續同向爬升時收住第三句，單步對比與情緒表跨度（3.5st）不變，
# 也不碰全域夾限（見下）：全域收緊 2.0→1.0st 的反事實量測只把實測超標
# 從 45/382 降到 42/382（最大 7.77→7.75st），代價是聲音更平——因為
# 實測跳變的主因不在 SSML：45 個超標對中 38 個是 3 秒窗橫跨對話邊界
# （窗內混了男女兩把聲音，中位數無意義）、14 個在單一 SSML 音高內
# （零 SSML 變化，純 Wavenet 聲調起伏，句內漂移可達 4.03st）。
# 所以本輪不動夾限值，只修 SSML 側真正失控的樓梯式爬升＋Shorts 未傳種子。
MAX_PITCH_DRIFT_3_CLAUSES_ST = 2.5


class PitchSlewLimiter:
    """逐句音高 slew-rate 限制器：單步夾限＋三句動量煞車，共用狀態機。

    plan_dialogue_pitches 與 build_ssml_inner 必須用同一台狀態機走同一
    串子句，否則 plan 算的種子與 build 實際用的音高會分叉（第三輪的教訓）。
    種子是 (prev, prev2) 二元組：上一句的結尾音高＋再上一句的結尾音高，
    煞車需要連續三句才能判斷；只帶一顆浮點數時 prev2 預設等於 prev（該
    對話首句的煞車窗口退化為單步夾限，不影響後續子句）。
    """

    def __init__(self, limit=None, max_drift=None):
        self.limit = (
            MAX_ADJACENT_PITCH_JUMP_ST if limit is None else float(limit)
        )
        self.max_drift = (
            MAX_PITCH_DRIFT_3_CLAUSES_ST if max_drift is None else float(max_drift)
        )
        self.prev = None
        self.prev2 = None

    def seed(self, prev_pitch_st):
        """設定起始狀態：None 為全新、浮點數為單一前值、(prev, prev2) 為完整狀態。"""
        if prev_pitch_st is None:
            self.prev = None
            self.prev2 = None
            return
        if isinstance(prev_pitch_st, (tuple, list)):
            prev, prev2 = (list(prev_pitch_st) + [None, None])[:2]
            self.prev = None if prev is None else float(prev)
            self.prev2 = None if prev2 is None else float(prev2)
            if self.prev is not None and self.prev2 is None:
                self.prev2 = self.prev
            return
        self.prev = float(prev_pitch_st)
        self.prev2 = self.prev

    def state(self):
        """目前狀態（可直接當下一段 build_ssml_inner 的種子）。"""
        return (self.prev, self.prev2)

    def clamp(self, target):
        """回傳夾限後的音高並推進狀態。單步不超過 limit；連續三句跨度不超過 max_drift。"""
        target = float(target)
        if self.prev is None:
            pitch = target
        else:
            pitch = max(self.prev - self.limit, min(self.prev + self.limit, target))
            if self.prev2 is not None:
                if max(self.prev2, self.prev, pitch) - min(self.prev2, self.prev, pitch) > self.max_drift:
                    if pitch >= self.prev:
                        pitch = min(pitch, min(self.prev2, self.prev) + self.max_drift)
                    else:
                        pitch = max(pitch, max(self.prev2, self.prev) - self.max_drift)
                    pitch = max(self.prev - self.limit, min(self.prev + self.limit, pitch))
        self.prev2, self.prev = self.prev, pitch
        return pitch


def _parse_pitch_st(pitch_text):
    """把 "+2.5st" / "-2.0st" 轉成浮點半音數；解析失敗回 0.0。"""
    try:
        return float(str(pitch_text or "").strip().removesuffix("st"))
    except (TypeError, ValueError):
        return 0.0


def _format_pitch_st(value):
    return f"{float(value):+.1f}st"


def clamp_adjacent_pitch(pitch_st, prev_pitch_st, limit=None):
    """Slew-rate 夾限：本句音高不得超出上一句 ±limit；首句不夾限。

    limit 預設在呼叫時才讀 MAX_ADJACENT_PITCH_JUMP_ST——舊寫法把常數
    綁在預設參數上（定義時求值），改常數不會改行為，round 4 修掉這個陷阱。
    """
    if limit is None:
        limit = MAX_ADJACENT_PITCH_JUMP_ST
    if prev_pitch_st is None:
        return float(pitch_st)
    return max(prev_pitch_st - limit, min(prev_pitch_st + limit, float(pitch_st)))
_EMOTION_TAG = re.compile(r"\[(excited|serious|data|analytical|debate)\]")
_NUMBER = re.compile(r"\$?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|\$?\d+(?:\.\d+)?%?")

_CN_DIGIT_MAP = {
    "零": "0", "〇": "0", "一": "1", "二": "2", "兩": "2", "三": "3",
    "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9",
}
_CN_NUMBER_CHARS = "零〇一二兩三四五六七八九十百千"

def strip_bracket_tags(text):
    """畫面、字幕與縮圖不得留下 [serious] 這類控制標籤。"""
    return re.sub(r"\[[^\]]*\]", "", str(text or "")).strip()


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

    # 星期名稱裡的數字不轉換：「週四」「週五」的四／五是星期幾，不是數量。
    # 沒有這個 lookbehind，「週四週五出」會被轉成「週4週五出」（2026-12-13）。
    # 「四週」（四個星期）的四前面不是週／周，仍會正常轉成 4。
    unit_pattern = re.compile(
        rf"(?<![週周])([{_CN_NUMBER_CHARS}]+)(?=(?:年|月|日|枚|顆|美元|倍|週|周|天|小時|分鐘|秒|個|次|位|項|家|筆|%))"
    )

    def unit_replacement(match):
        number = _chinese_number_to_int(match.group(1))
        return str(number) if number is not None else match.group(0)

    return unit_pattern.sub(unit_replacement, value)


def sanitize_text(text, normalize_numerals=True, for_display=False):
    """腳本、字幕、簡報共用的後處理：角色名、禁忌詞、台幣字樣。

    for_display=True 時是顯示用文字（投影片標題／內文、字幕）：不套用
    AI→自動化這條純發音規則——TTS 把 "AI" 念成「自動化」比較順口，
    但顯示文字必須與劇本／章節用詞一致（run 49108840641：劇本寫
    「AI貨幣」，投影片卻顯示「自動化貨幣」）。口播（for_display=False）
    維持原樣，仍把 AI 轉成自動化給 TTS 念。
    """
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
    if not for_display:
        # 純發音規則：只在口播文字套用，顯示文字（display_text）跳過。
        cleaned = re.sub(r"(?<![A-Za-z])AI(?![A-Za-z])", "自動化", cleaned)
    cleaned = re.sub(r"(?:新台幣|台幣)", "美元", cleaned)
    cleaned = re.sub(r"NT\$\s*", "$", cleaned)
    cleaned = re.sub(r"\bTWD\b", "USD", cleaned, flags=re.I)
    cleaned = re.sub(r"(公開資訊\s*){2,}", "公開資訊", cleaned)
    cleaned = re.sub(r"第\s*\d+\s*則\s*新聞", "最新消息", cleaned)
    cleaned = re.sub(r"新聞\s*\d+[、：:，]?", "最新消息", cleaned)
    cleaned = re.sub(r"(?:本|這|該)?新聞\s*[一二三四五六七八九十\d]+", "最新消息", cleaned)
    if normalize_numerals:
        cleaned = normalize_chinese_numerals(cleaned)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def display_text(text):
    """顯示用文字（投影片、字幕）：與 sanitize_text 相同，但不套用
    AI→自動化等純發音規則，顯示用詞與劇本／章節保持一致。"""
    return sanitize_text(text, for_display=True)


def infer_emotion(raw):
    """依語意判斷嚴肅、驚喜、質疑或分析語氣。"""
    found = _EMOTION_TAG.findall(raw)
    if found:
        return found[0]
    if re.search(r"下跌|暴跌|回撤|跌破|下殺|風險|謹慎|浮虧|恐慌|走弱|"
                 r"警訊|警告|不代表|未必|尚未|代價|損失|漏洞|攻擊", raw):
        return "serious"
    # 標點本身就是情緒：驚嘆號要念得興奮、拖長的「……」要念得沉緩，
    # 即使句裡沒有情緒關鍵詞。放在嚴肅關鍵詞之後、反問之前。
    stripped = str(raw or "").strip()
    if stripped.endswith("！") or stripped.endswith("!"):
        return "excited"
    if stripped.endswith("……") or stripped.endswith("..."):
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

    def _under_10000(number):
        if number == 0:
            return "零"
        if number < 10:
            return digits[number]
        if number < 20:
            return "十" + (digits[number % 10] if number % 10 else "")
        if number < 100:
            return digits[number // 10] + "十" + (digits[number % 10] if number % 10 else "")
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

    def integer_spoken(value):
        number = int(value)
        if number < 0:
            return "負" + integer_spoken(-number)
        if number < 10000:
            return _under_10000(number)
        if number < 100_000_000:
            wan, rem = divmod(number, 10000)
            if rem == 0:
                return _under_10000(wan) + "萬"
            sep = "零" if rem < 1000 else ""
            return _under_10000(wan) + "萬" + sep + _under_10000(rem)
        if number < 1_000_000_000_000:
            yi, rem = divmod(number, 100_000_000)
            if rem == 0:
                return integer_spoken(yi) + "億"
            sep = "零" if rem < 10_000_000 else ""
            return integer_spoken(yi) + "億" + sep + integer_spoken(rem)
        return str(number)

    def decimal_spoken(value):
        clean_value = str(value).replace(",", "").replace("，", "")
        prefix = ""
        if clean_value.startswith("-"):
            prefix = "負"
            clean_value = clean_value[1:]
        elif clean_value.startswith("+"):
            prefix = "正"
            clean_value = clean_value[1:]
        whole, fraction = clean_value.split(".", 1)
        return prefix + integer_spoken(whole) + "點" + "".join(digits[int(ch)] for ch in fraction)

    def percent_spoken(match):
        sign = match.group(1) or ""
        value = match.group(2).replace(",", "").replace("，", "")
        spoken = decimal_spoken(value) if "." in value else integer_spoken(value)
        prefix = "負" if sign == "-" else "正" if sign == "+" else ""
        return prefix + "百分之" + spoken

    # Handle the complete percentage first: 46.75% -> 百分之四十六點七五.
    s = re.sub(
        r"(?<![\d.A-Za-z])([+-])?(\d[\d,，]*(?:\.\d+)?)\s*[%％]",
        percent_spoken,
        s,
    )

    def ratio_spoken(match):
        left, right = match.group(1), match.group(2)
        left = decimal_spoken(left) if "." in left else integer_spoken(left)
        right = decimal_spoken(right) if "." in right else integer_spoken(right)
        return f"{left}比{right}"

    s = re.sub(r"(?<!\d)(\d+(?:\.\d+)?)\s*[:：]\s*(\d+(?:\.\d+)?)(?!\d)", ratio_spoken, s)
    s = re.sub(
        r"(?<![\d.A-Za-z])([+-])?(\d+(?:[,，]\d+)*\.\d+)(?![\d.])",
        lambda match: decimal_spoken((match.group(1) or "") + match.group(2)),
        s,
    )
    return s


def _iter_ssml_clauses(text):
    """依 SSML 的切分規則，把一段口播拆成 (子句, 明確情緒) 序列。

    與 build_ssml_inner 用同一套切分（段落 → 情緒標籤 → 子句），讓
    plan_dialogue_pitches 的預先夾限與實際 SSML 用同一份子句序列，
    不會因切分不同而算錯音高。
    """
    raw = str(text or "")
    for paragraph in raw.splitlines() or [raw]:
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        active_emotion = None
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
                yield clause, active_emotion


def _clause_target_pitch_st(clause, explicit_emotion):
    """一句子句的目標音高（未夾限）：情緒表音高，問句再抬 +1.0st。"""
    emotion = explicit_emotion or infer_emotion(clause)
    is_question = bool(re.search(r"(?:嗎|呢|為什麼|難道)[？?]?$|[？?]$", clause.strip()))
    style = _EMOTION[emotion]
    return _parse_pitch_st(
        "+1.0st" if is_question and emotion != "debate" else style["pitch"]
    )


def plan_dialogue_pitches(dialogues):
    """依對話順序預先計算每句對話的起始音高狀態（跨對話夾限＋動量煞車）。

    回傳與 dialogues 等長的 list，每項是 (prev_pitch_st, prev2_pitch_st)
    二元組：該對話第一句子句應繼承的上一句結尾音高與再上一句結尾音高
    （首句為 (None, None)）。平行合成時每句對話帶入自己的起始狀態，
    相鄰句（即使分屬不同對話）跳變就不再超過 2.0st、連續三句跨度不超過
    2.5st。舊寫法只在每次 build_ssml_inner 呼叫內夾限，對話邊界一到就
    重置，才會出現 8.41st 的跳變（2026-12-13 重測）；第五輪起種子改為
    二元組，因為動量煞車需要連續三句的狀態，只帶一顆浮點數會在對話首句
    漏掉跨邊界的樓梯（真實劇本 +2.0→0.0→−1.5 即為一例）。
    """
    limiter = PitchSlewLimiter()
    starting_states = []
    for _role, text in (dialogues or []):
        starting_states.append(limiter.state())
        for clause, explicit_emotion in _iter_ssml_clauses(text):
            # 與真實 TTS 路徑一致：synth_audio_segment 先對全文做
            # pronounce_for_tts（數字轉中文讀法）再產生 SSML；數字轉讀法後
            # data 句會改判 analytical（2026-12-13 劇本實測 8 句翻轉）。
            # 直接用原文模擬會算錯種子音高（最大 1.5st 誤差），下一句對話
            # 的第一句就可能從錯誤的夾限窗口起跳——round 4 起 plan 也在
            # 讀法後的子句上模擬，與 build_ssml_inner 收到的輸入完全一致。
            spoken_clause = pronounce_for_tts(clause)
            target = _clause_target_pitch_st(spoken_clause, explicit_emotion)
            limiter.clamp(target)
    return starting_states


def build_ssml_inner(text, uniform_audio_rate=False, prev_pitch_st=None):
    """Build emotion-aware SSML；逐句 prosody 同時控制語速與音高。

    uniform_audio_rate=True 時只保留音高（舊版 B 方案，現已無產線使用，
    僅供測試與相容）。預設逐句都帶 rate，情緒的語速起伏由此承擔；
    audioConfig 只給統一的 1.16x 基準，不再依情緒加乘。"""
    raw = str(text or "")
    rendered = []
    # Slew-rate 狀態：PitchSlewLimiter（單步夾限＋三句動量煞車），跨段落連續。
    # prev_pitch_st 由呼叫端帶入上一句對話的結尾狀態（plan_dialogue_pitches
    # 預先算好的 (prev, prev2) 二元組），讓夾限與煞車跨越對話邊界；帶單一
    # 浮點數時 prev2 預設等於該值；不帶時首句不夾限（舊行為）。
    limiter = PitchSlewLimiter()
    limiter.seed(prev_pitch_st)
    limiter_cell = [limiter]  # 閉包用：render_clause 與外層共用同一台狀態機

    def render_clause(clause, explicit_emotion):
        emotion = explicit_emotion or infer_emotion(clause)
        # 禁止在此處把已轉成中文讀法的小數／百分比還原回阿拉伯數字，
        # 否則 Google Cloud TTS 遇到小數或 <say-as interpret-as="cardinal"> 會吞掉數值。
        spoken = sanitize_text(clause, normalize_numerals=False)
        if not spoken:
            return
        spoken = pronounce_for_tts(spoken)
        spoken = _NUMBER.sub(
            lambda match: match.group(0).replace(",", "").replace("，", "").replace("$", ""), spoken
        )
        spoken = html.escape(spoken, quote=False)
        # 僅對純整數套用適度停頓與強調，不使用 <say-as interpret-as="cardinal">，
        # 避免 Google Cloud TTS（cmn-TW）在相鄰小數或中文單位時靜默略過數字。
        spoken = re.sub(
            r"(?<![.\d])(\d{3,})(?![.\d])",
            r'<break time="100ms"/><emphasis level="moderate">\1</emphasis>',
            spoken,
        )
        spoken = re.sub(
            r"(關鍵在於|真正重要的是|不能忽略|核心問題|"
            r"但這不代表|反過來看|反過來|值得注意的是|最重要的是|"
            r"原因在於|真正的問題|換句話說|需要注意的是|"
            r"但是|可是|不過|然而)",
            r'<emphasis level="strong">\1</emphasis>',
            spoken,
        )
        # 反問句與疑問句要有可聽見的句尾抬升；句尾抬升與該句情緒的音高疊加在同一 prosody 內。
        # 問句抬升已由 +2.0st 壓到 +1.0st（Mo：聽感優先，抬太高更怪）。
        # 目標音高由 _clause_target_pitch_st 統一算（與 plan_dialogue_pitches 共用）。
        style = _EMOTION[emotion]
        # Slew-rate 夾限＋動量煞車：本句音高不得超出上一句 ±MAX_ADJACENT_PITCH_JUMP_ST，
        # 且連續三句跨度不得超過 MAX_PITCH_DRIFT_3_CLAUSES_ST，聲音用滑的、不跳。
        # 與 plan_dialogue_pitches 共用 PitchSlewLimiter，兩邊永遠一致。
        pitch_st = limiter_cell[0].clamp(
            _clause_target_pitch_st(clause, explicit_emotion)
        )
        pitch = _format_pitch_st(pitch_st)
        prosody = (
            f'<prosody pitch="{pitch}">'
            if uniform_audio_rate else
            f'<prosody rate="{style["rate"]}" pitch="{pitch}">'
        )
        spoken = re.sub(r"([，、])", r'\1<break time="70ms"/>', spoken)
        spoken = re.sub(r"([。！？!?])", r'\1<break time="170ms"/>', spoken)
        # 冷笑話停頓：逐字稿用「……」表示停頓，轉成現有 SSML <break> 標記。
        # [pause] 不是支援的標記（sanitize_text 會直接 strip 掉，不產生停頓），
        # 不要發明新的 SSML 標籤；停頓只用「……」。
        spoken = re.sub(r"…{2,}", '<break time="400ms"/>', spoken)
        spoken = re.sub(r"…", '<break time="250ms"/>', spoken)
        rendered.append(
            prosody + f'<break time="{style["break"]}"/>{spoken}</prosody>'
        )

    for clause, active_emotion in _iter_ssml_clauses(raw):
        render_clause(clause, active_emotion)
    return "".join(rendered)


def split_keeping_numbers(segment, limit=20):
    """字幕斷行不得切斷完整數字與緊鄰單位。"""
    tokens = re.findall(
        r"(?:NT\$|US\$|USD\$|\$)?[-+]?\d+(?:[,，]\d+)*(?:\.\d+)?%?"
        r"(?:萬美元|億美元|萬枚|億枚|萬元|億元|美元|美金|萬|億|兆|元|枚|顆|倍|點|筆|家|人|次|個|項|位|年|月|週|周|日|天|小時|分鐘|秒)?"
        r"|[A-Za-z]{2,14}|\s+|\S",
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
