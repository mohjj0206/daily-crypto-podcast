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

# D 方案（2026-12-12，取代 C 方案的標籤／標點情緒）：敘事角色→TTS 情緒管線。
# C 方案的問題：整段對白共用一個 [tag] 情緒，serious／data 佔 49/60 段，
# 多數子句落在音高接近的 serious（-3.5st）與 data（-1.0st），實測句間音高
# 標準差只有男 1.70／女 1.54st（以對白時間軸 speaker 標籤重算，非 F0 分群
# 假象）。D 方案改走三層：(1) 每個子句依敘事角色（提問／揭曉／反轉／笑點／
# 結論）調整音高，讓同一段內的子句也有起伏；(2) 子句序號輪替 ±1.0st 微抖動
# 與 ±3% 語速微抖動，避免連續子句停在同一音高；(3) 情緒表本身加寬到
# 11.0st（serious -5.0 到 excited +6.0）。[tag] 仍是段落基準情緒；角色
# 調整只在 serious／data／analytical 基準上作用（excited／debate 本來就高，
# 不再疊加）。全頻道基準語速維持 1.2x，SSML rate 是相對於 audioConfig
# 1.2x 基準的相對倍率（有效語速 = 1.2 × rate），不是絕對語速；audioConfig
# 不再依情緒另外加乘，否則興奮句會衝到 1.4x 以上。
_EMOTION = {
    "excited": {"rate": "105%", "pitch": "+6.0st", "break": "90ms"},
    "serious": {"rate": "84%", "pitch": "-5.0st", "break": "360ms"},
    "data": {"rate": "84%", "pitch": "-0.5st", "break": "310ms"},
    "analytical": {"rate": "98%", "pitch": "+2.0st", "break": "190ms"},
    "debate": {"rate": "96%", "pitch": "+5.0st", "break": "100ms"},
}

# 敘事角色→音高調整（半音）。同一子句符合多個角色時取最大者，不疊加。
# 提問由句尾 ？／嗎／呢 另行處理（見 build_ssml_inner），不在此表。
_ROLE_PITCH_DELTA = (
    ("punchline", 4.0, re.compile(r"哈哈|好笑|笑死|冷笑話|開玩笑")),
    ("reveal", 3.0, re.compile(r"其實|原來|真相|答案是|關鍵是|重點是|換句話說|白話說|說穿了")),
    ("reversal", 2.5, re.compile(r"但是|可是|不過|然而|沒想到|結果|反過來|反過來看")),
    ("conclusion", 1.5, re.compile(r"^所以|^總之|^總結|^記住|^最後|整理一下")),
)

# 子句序號輪替的微抖動：第一句維持基準音高／語速，第二句略高略快，
# 第三句略低略慢，之後循環。保證連續子句不會停在同一音高。
_CLAUSE_PITCH_JITTER_ST = (0.0, 1.0, -1.0)
_CLAUSE_RATE_JITTER = (1.00, 1.03, 0.97)

# F1（2026-12-12，run 48910323641 驗收 13 項女聲 2.73st 未過）：
# 女聲 Wavenet-A 對同一 SSML 音高指令的實測起伏小於男聲（紙面 3.05st，
# 實測女 2.73st、男 2.96st），故女聲的音高幅度要放大。PITCH_SCALE_BY_VOICE
# 由 media/tts.py 依說話者嗓音帶入 build_ssml_inner(pitch_scale=...)。
# 另設紙面→實測校正門檻：女聲紙面須 ≥3.3st 才放行（見
# scripts/small_scale_verify.py），男聲 ≥2.8st。
PITCH_SCALE_BY_VOICE = {"female": 1.25, "male": 1.0}

# E 方案（2026-12-12，H5，取代 D 方案的子句級跳音做法）：句內音高輪廓。
# D 方案停滯的原因（女聲實測 2.73→2.78st，第 4 次失敗）：驗收量測
# scripts/measure_narration_prosody.py 算的是「3 秒窗內」的 F0 標準差，
# 不是句間中位數的標準差。D 方案把音高跳動放在子句邊界，一個 3 秒窗
# 裡大多只有一個子句，窗內 F0 幾乎是同一音高＋自然語調，SSML 跳音
# 再大也進不了窗內標準差；紙面句間標準差（女 3.96st）因此系統性高估
# 實測（女 2.78st）。E 方案改在「每個子句內部」做音高輪廓：把一句話
# 切成起／承／轉三段，每段各給一個音高（依情緒上升、下降或波浪），
# 讓 3 秒窗內真的有音高在動。D 方案的敘事角色調整與對比輪替保留為
# 子句基準音高；輪廓只在基準上疊加，不改情緒判斷。
# 輪廓偏移（半音，不乘 pitch_scale）：第一段永遠是 0，
# 即子句基準音高不變（現有測試契約：單子句 [serious] 仍是 -5.0st），
# 後兩段才偏離基準——窗內 F0 由後兩段拉開。疑問句一律句尾上揚。
# 偏移不乘 scale：女聲基準已 ×1.25，再乘會把後段頂到 ±10st 箝制，
# 兩段同時箝制在 -10.0st 反而吃掉輪廓形狀。
# 疑問句輪廓是 (0, 1, 3)：疑問基準已含舊版 +2.0st 抬升（測試契約：
# [analytical] 問句第一段 +4.0st），輪廓只再加句尾上揚，末段 +7.0st。
_CLAUSE_PITCH_CONTOUR = {
    "excited": (0.0, 2.0, 4.0),
    "debate": (0.0, 2.0, 4.0),
    "serious": (0.0, -2.0, -3.5),
    "data": (0.0, 4.0, 0.0),
    "analytical": (0.0, 4.0, -1.0),
}
_QUESTION_PITCH_CONTOUR = (0.0, 1.0, 3.0)

# 連續同情緒對比輪替：同一情緒連續出現 3 句以上時，從第 3 句起交替
# ±CONTRAST_PITCH_ST，避免整段嚴肅句全部擠在同一個音高（MVRV 草稿
# serious 佔 24/46 行，是韻律拉不開的主因之一）。這是韻律層面的對比
# 手段，不改情緒判斷本身；音高仍箝制在 ±10.0st 內。
CONTRAST_PITCH_ST = 2.5
CONTRAST_RUN_MIN = 3


def _clause_role_pitch_delta(clause, emotion, multi_clause=False):
    """敘事角色帶來的音高調整（半音）與角色名。

    只調整 serious／data／analytical 這三個偏平的基準；excited／debate
    本來就高，不再疊加。短感嘆句（≤14 字且以 ！結尾）視為笑點。
    只有多子句段落才套用角色調整：單子句段落的音高由段落情緒標籤決定，
    角色調整若直接抬升整段，會把段落中位數拉向中間、反而壓縮段落間的
    音高標準差；多子句段落的角色調整製造段內對比，不動段落中位數。
    """
    if emotion in ("excited", "debate") or not multi_clause:
        return 0.0, ""
    text = str(clause or "")
    stripped = text.strip()
    core = re.sub(r"[。！？!?；;，、\s…]", "", stripped)
    if len(core) <= 14 and stripped.endswith(("！", "!")):
        return 4.0, "punchline"
    best_delta, best_role = 0.0, ""
    for role, delta, pattern in _ROLE_PITCH_DELTA:
        if pattern.search(text) and delta > best_delta:
            best_delta, best_role = delta, role
    return best_delta, best_role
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

    unit_pattern = re.compile(
        rf"([{_CN_NUMBER_CHARS}]+)(?=(?:年|月|日|枚|顆|美元|倍|週|周|天|小時|分鐘|秒|個|次|位|項|家|筆|%))"
    )

    def unit_replacement(match):
        number = _chinese_number_to_int(match.group(1))
        return str(number) if number is not None else match.group(0)

    return unit_pattern.sub(unit_replacement, value)


def sanitize_text(text, normalize_numerals=True):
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
    if normalize_numerals:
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


def _split_contour_segments(text):
    """E 方案：把一個子句切成最多三段，供句內音高輪廓使用。

    優先在頓號／逗號／分號處切（標點留在前一段尾）；沒有標點且夠長
    （≥12 字）時按字數均分三段；短句不切（單一 prosody，基準音高不變）。
    切點不落在 HTML 實體（&...;）中間，也不切斷數字詞組（九千四百二十五
    點七四萬元 必須整段在同一個 prosody 內，TTS 才會連讀）與對比詞組
    （真正重要的是／但是 等，否則 <emphasis> 標記套不上）。
    """
    plain = str(text or "")
    if not plain:
        return []
    parts = re.split(r"(?<=[，、；])", plain)
    parts = [part for part in parts if part]
    if len(parts) >= 3:
        return parts[:3] if len(parts) == 3 else [parts[0], parts[1], "".join(parts[2:])]
    if len(parts) == 2:
        return parts
    if len(plain) < 12:
        return [plain]
    chars = list(plain)
    third = max(1, len(chars) // 3)
    cuts = [third, third * 2]
    # 數字詞組的字元集（pronounce_for_tts 已把阿拉伯數字轉成中文讀法，
    # 故以中文數字為主，阿拉伯數字與小數點也一併保護）。
    _NUMERAL_CHARS = set("0123456789零〇一二兩三四五六七八九十百千萬億點.．％%元角分")
    # 對比詞組：與下方的 <emphasis level="strong"> 規則同一份詞表。
    _NO_SPLIT_PHRASES = (
        "關鍵在於", "真正重要的是", "不能忽略", "核心問題", "但這不代表",
        "反過來看", "反過來", "值得注意的是", "最重要的是", "原因在於",
        "真正的問題", "換句話說", "需要注意的是", "但是", "可是", "不過", "然而",
    )

    def _protected_spans():
        """切點不可落入的區間（左閉右開）：數字詞組與對比詞組。"""
        spans = []
        index = 0
        while index < len(chars):
            if chars[index] in _NUMERAL_CHARS:
                end = index
                while end < len(chars) and chars[end] in _NUMERAL_CHARS:
                    end += 1
                spans.append((index, end))
                index = end
            else:
                index += 1
        for phrase in _NO_SPLIT_PHRASES:
            pos = plain.find(phrase)
            while pos != -1:
                spans.append((pos, pos + len(phrase)))
                pos = plain.find(phrase, pos + 1)
        return spans

    spans = _protected_spans()

    def _valid_cut(index):
        return all(not (start < index < end) for start, end in spans)

    def _safe_cut(index):
        while index < len(chars) and chars[index] == ";":
            index += 1
        window = "".join(chars[max(0, index - 6):index])
        if "&" in window and ";" not in window:
            while index < len(chars) and chars[index] != ";":
                index += 1
            index += 1
        index = min(max(index, 1), len(chars) - 1)
        if _valid_cut(index):
            return index
        # 切點落在受保護區間內：先往後移到區間尾端，區間已到句尾時
        # 改往前移到區間開頭；前後都無合法位置時回傳 1（呼叫端再降級）。
        forward = index
        while forward < len(chars) and not _valid_cut(forward):
            forward += 1
        if forward < len(chars):
            return forward
        backward = index
        while backward > 1 and not _valid_cut(backward):
            backward -= 1
        return backward

    cut1 = _safe_cut(cuts[0])
    if not _valid_cut(cut1):
        return [plain]
    cut2 = _safe_cut(cuts[1])
    if cut2 <= cut1 or not _valid_cut(cut2):
        # 三段切不開（例如數字詞組佔滿整句）：找 cut1 之後第一個合法切點，
        # 沒有就只切兩段，數字詞組仍完整留在第二段。
        later = cut1 + 1
        while later < len(chars) and not _valid_cut(later):
            later += 1
        if later >= len(chars):
            return ["".join(chars[:cut1]), "".join(chars[cut1:])]
        cut2 = later
    return ["".join(chars[:cut1]), "".join(chars[cut1:cut2]), "".join(chars[cut2:])]


def build_ssml_inner(text, uniform_audio_rate=False, pitch_scale=1.0):
    """Build emotion-aware SSML；逐句 prosody 同時控制語速與音高。

    uniform_audio_rate=True 時只保留音高（舊版 B 方案，現已無產線使用，
    僅供測試與相容）。預設逐句都帶 rate，情緒的語速起伏由此承擔；
    audioConfig 只給統一的 1.2x 基準，不再依情緒加乘。
    pitch_scale：音高幅度倍率（F1 按嗓音校正：女聲 1.25、男聲 1.0）。
    基準音高、敘事角色調整、疑問抬升與微抖動都同倍率放大，結果箝制在
    ±10.0st 內；語速不受 pitch_scale 影響。E 方案（H5）：每個子句再切
    最多三段，後兩段按情緒輪廓偏離基準（輪廓偏移不乘 pitch_scale，
    避免女聲基準已 ×1.25 後又頂到 ±10st 箝制），讓 3 秒窗內真的有音高
    在動；短句不切，第一段永遠是子句基準音高。"""
    raw = str(text or "")
    rendered = []
    clause_counter = [0]
    emotion_run = {"emotion": None, "count": 0}
    try:
        pitch_scale = float(pitch_scale)
    except (TypeError, ValueError):
        pitch_scale = 1.0
    if pitch_scale <= 0:
        pitch_scale = 1.0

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
        # E 方案（H5）：句內音高輪廓。先把子句切成最多三段（標點處切，
        # 短句不切），每段各給一個音高：第一段＝子句基準音高（D 方案的
        # 角色調整／對比輪替／疑問抬升都算在基準裡），後兩段按情緒輪廓
        # 偏離基準，讓 3 秒窗內真的有音高在動。強調與停頓標記按段套用，
        # 避免把 <emphasis> 標籤從中間切開。
        segments = _split_contour_segments(spoken)
        # 反問句與疑問句要有可聽見的句尾抬升；句尾抬升與該句情緒的音高疊加在同一 prosody 內。
        is_question = bool(re.search(r"(?:嗎|呢|為什麼|難道)[？?]?$|[？?]$", clause.strip()))
        style = _EMOTION[emotion]
        # 抖動序號跨段落連續累計，不在每段開頭重設，否則每段第一句都落在基準音高。
        clause_index = clause_counter[0]
        clause_counter[0] += 1
        jitter_index = int(clause_index) % len(_CLAUSE_PITCH_JITTER_ST)
        jitter = _CLAUSE_PITCH_JITTER_ST[jitter_index] * pitch_scale
        # 連續同情緒輪替：同一情緒連到第 3 句起，交替加／減對比音高，
        # 避免長串嚴肅句全部停在同一音高。跨段落呼叫時（生產每行對白各
        # 自建 SSML）輪替在每行內重新累計，仍能打散行內連續子句。
        if emotion_run["emotion"] == emotion:
            emotion_run["count"] += 1
        else:
            emotion_run["emotion"] = emotion
            emotion_run["count"] = 1
        contrast = 0.0
        if emotion_run["count"] >= CONTRAST_RUN_MIN:
            contrast = (
                CONTRAST_PITCH_ST if emotion_run["count"] % 2 == 1
                else -CONTRAST_PITCH_ST
            )
        base_pitch = float(str(style["pitch"]).replace("st", ""))
        if is_question and emotion != "debate":
            # 疑問句保留舊版 +2.0st 抬升（測試契約：[analytical] 問句第一段
            # +4.0st），句尾上揚再由輪廓後兩段承擔（+1.0／+3.0st），
            # 不疊加敘事角色調整。
            clause_pitch = base_pitch * pitch_scale + 2.0 * pitch_scale + jitter + contrast
            contour = _QUESTION_PITCH_CONTOUR
        else:
            role_delta, _role = _clause_role_pitch_delta(
                clause, emotion, multi_clause=len(clauses) >= 2
            )
            clause_pitch = (
                base_pitch * pitch_scale
                + role_delta * pitch_scale
                + jitter + contrast
            )
            contour = _CLAUSE_PITCH_CONTOUR.get(emotion, (0.0, 4.0, -1.0))
        for segment_index, segment in enumerate(segments):
            segment_pitch = max(
                -10.0,
                min(10.0, clause_pitch + contour[min(segment_index, 2)]),
            )
            pitch = f"{segment_pitch:+.1f}st"
            if uniform_audio_rate:
                prosody = f'<prosody pitch="{pitch}">'
            else:
                rate_value = float(str(style["rate"]).rstrip("%")) * _CLAUSE_RATE_JITTER[jitter_index]
                rate = f"{rate_value:.1f}".rstrip("0").rstrip(".") + "%"
                prosody = f'<prosody rate="{rate}" pitch="{pitch}">'
            # 僅對純整數套用適度停頓與強調，不使用 <say-as interpret-as="cardinal">，
            # 避免 Google Cloud TTS（cmn-TW）在相鄰小數或中文單位時靜默略過數字。
            segment = re.sub(
                r"(?<![.\d])(\d{3,})(?![.\d])",
                r'<break time="160ms"/><emphasis level="moderate">\1</emphasis>',
                segment,
            )
            segment = re.sub(
                r"(關鍵在於|真正重要的是|不能忽略|核心問題|"
                r"但這不代表|反過來看|反過來|值得注意的是|最重要的是|"
                r"原因在於|真正的問題|換句話說|需要注意的是|"
                r"但是|可是|不過|然而)",
                r'<emphasis level="strong">\1</emphasis>',
                segment,
            )
            segment = re.sub(r"([，、])", r'\1<break time="110ms"/>', segment)
            segment = re.sub(r"([。！？!?])", r'\1<break time="240ms"/>', segment)
            # 冷笑話停頓：逐字稿用「……」表示停頓，轉成現有 SSML <break> 標記。
            # [pause] 不是支援的標記（sanitize_text 會直接 strip 掉，不產生停頓），
            # 不要發明新的 SSML 標籤；停頓只用「……」。
            segment = re.sub(r"…{2,}", '<break time="400ms"/>', segment)
            segment = re.sub(r"…", '<break time="250ms"/>', segment)
            # 只有第一段帶段落開頭的情緒停頓，後段不重複。
            lead_break = f'<break time="{style["break"]}"/>' if segment_index == 0 else ""
            rendered.append(prosody + lead_break + segment + "</prosody>")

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
