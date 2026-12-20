"""Dual-track Subtitle & TTS Number Engine for 幣圈報報.

Architecture:
1. Display Track (normalize_display_text):
   - On-screen subtitles ALWAYS render numeric values with Arabic digits & standard
     symbols ($47,067, $47K, $3.13億, +3.18%, -$902.4M, +$47.7M, 12, 11週, 3次,
     2026年12月20日) — NEVER Chinese numeral words.
   - Preserves natural non-numeric Chinese idioms (冰火兩重天, 一波, 一舉, 萬一,
     第一時間, 一下子, 一旦, 一直, 一起, 一邊, 老話一句, etc.).

2. Spoken TTS Track (build_tts_text):
   - Converts every number, decimal, currency, percentage, abbreviation (K/M/B),
     date, and unit into 100% unambiguous spoken Mandarin with explicit decimal
     point ("點") and units ("美元", "億", "萬", "百分之") so Edge-TTS never drops
     a unit or splits decimal digits.
"""

from __future__ import annotations

import re

_CN_DIGITS = "零一二三四五六七八九"
_CN_DIGIT_MAP: dict[str, int] = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "两": 2,
    "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
_CN_SMALL_UNITS: dict[str, int] = {"十": 10, "百": 100, "千": 1000}


def int_to_mandarin(n: int) -> str:
    """Convert a non-negative integer to natural spoken Mandarin."""
    if n < 0:
        return "負" + int_to_mandarin(-n)
    if n == 0:
        return "零"
    if n < 10:
        return _CN_DIGITS[n]
    if n < 20:
        return "十" + ("" if n == 10 else _CN_DIGITS[n % 10])

    def _under_10000(val: int, pad_zero: bool = False) -> str:
        if val == 0:
            return ""
        parts: list[str] = []
        units = [(1000, "千"), (100, "百"), (10, "十"), (1, "")]
        need_zero = pad_zero
        for div, uname in units:
            d = (val // div) % 10
            if d > 0:
                if need_zero and (parts or pad_zero):
                    parts.append("零")
                need_zero = False
                if div == 10 and d == 1 and not parts and not pad_zero:
                    parts.append("十")
                else:
                    parts.append(_CN_DIGITS[d] + uname)
            else:
                if parts or (pad_zero and div < 1000):
                    need_zero = True
                elif pad_zero and div == 1000:
                    need_zero = True
        return "".join(parts)

    if n >= 100_000_000:
        yi = n // 100_000_000
        rem = n % 100_000_000
        s = int_to_mandarin(yi) + "億"
        if rem == 0:
            return s
        wan = rem // 10_000
        tail = rem % 10_000
        if wan > 0:
            s += _under_10000(wan, pad_zero=(wan < 1000)) + "萬"
            if tail > 0:
                s += _under_10000(tail, pad_zero=(tail < 1000))
        else:
            s += "零" + _under_10000(tail, pad_zero=False)
        return s

    if n >= 10_000:
        wan = n // 10_000
        rem = n % 10_000
        s = _under_10000(wan, pad_zero=False) + "萬"
        if rem == 0:
            return s
        s += _under_10000(rem, pad_zero=(rem < 1000))
        return s

    return _under_10000(n, pad_zero=False)


def decimal_str_to_mandarin(num_str: str) -> str:
    """Convert an Arabic numeric string (int or decimal, optional commas/sign) to Mandarin."""
    s = num_str.replace(",", "").strip()
    prefix = ""
    if s.startswith("+"):
        prefix = "正"
        s = s[1:]
    elif s.startswith("-"):
        prefix = "負"
        s = s[1:]

    if "." in s:
        int_part, frac_part = s.split(".", 1)
        int_val = int(int_part) if int_part else 0
        frac_spoken = "".join(_CN_DIGITS[int(ch)] for ch in frac_part if ch.isdigit())
        return f"{prefix}{int_to_mandarin(int_val)}點{frac_spoken}"
    return f"{prefix}{int_to_mandarin(int(s))}"


def _format_decimal_clean(val: float) -> str:
    return f"{val:.4f}".rstrip("0").rstrip(".")


def _parse_cn_int(cn: str) -> int | None:
    if not cn:
        return None
    if all(ch in _CN_DIGIT_MAP for ch in cn) and len(cn) >= 2:
        if "零" in cn or "〇" in cn or len(cn) == 4:
            return int("".join(str(_CN_DIGIT_MAP[ch]) for ch in cn))

    total = 0
    section = 0
    num = 0
    has_any = False
    for i, ch in enumerate(cn):
        if ch in _CN_DIGIT_MAP:
            num = _CN_DIGIT_MAP[ch]
            has_any = True
        elif ch in _CN_SMALL_UNITS:
            unit = _CN_SMALL_UNITS[ch]
            if num == 0 and ch == "十" and (i == 0 or cn[i - 1] in ("零", "萬", "億")):
                num = 1
            section += num * unit
            num = 0
            has_any = True
        elif ch == "萬":
            section = (section + num) * 10_000
            total += section
            section = 0
            num = 0
            has_any = True
        elif ch == "億":
            section = (section + num) * 100_000_000
            total += section
            section = 0
            num = 0
            has_any = True
        else:
            return None

    if not has_any:
        return None
    if num > 0 and len(cn) >= 2 and cn[-2] in ("萬", "千", "百"):
        prev_u = {"萬": 1000, "千": 100, "百": 10}[cn[-2]]
        num *= prev_u
    result = total + section + num
    if result == 0 and "零" not in cn and "〇" not in cn:
        return None
    return result


def _parse_cn_number_str(cn: str) -> str | None:
    if "點" in cn:
        left, right = cn.split("點", 1)
        if not right or not all(ch in _CN_DIGIT_MAP for ch in right):
            return None
        int_val = _parse_cn_int(left) if left else 0
        if int_val is None:
            return None
        frac = "".join(str(_CN_DIGIT_MAP[ch]) for ch in right)
        return f"{int_val}.{frac}"
    val = _parse_cn_int(cn)
    if val is None:
        return None
    return str(val)


def _format_comma_num(num_str: str) -> str:
    if "." in num_str:
        ip, fp = num_str.split(".", 1)
        iv = int(ip)
        return f"{iv:,}.{fp}" if iv >= 1000 else f"{iv}.{fp}"
    iv = int(num_str)
    return f"{iv:,}" if iv >= 1000 else str(iv)


_PROTECTED_IDIOMS = [
    "冰火兩重天", "第一時間", "老話一句", "千真萬確", "千奇百怪", "四面八方",
    "五花八門", "六神無主", "七上八下", "九牛一毛", "十之八九", "萬箭齊發",
    "三不五時", "一下子", "一轉眼", "一口氣", "一個勁", "一點點", "一方面",
    "一波", "一舉", "萬一", "一旦", "一直", "一起", "一邊", "一樣", "一般",
    "一堆", "一路", "一心", "一再", "一切", "一些", "一連", "一臉", "一夕",
    "一早", "一手", "一腳", "一把", "一句", "一塊", "一窩蜂", "一面倒",
    "兩難", "兩邊", "兩頭", "兩手", "八成",
]

_CN_NUM_CHARS = r"[零〇一二兩两三四五六七八九十百千萬億點]"
_CN_INT_CHARS = r"[零〇一二兩两三四五六七八九十百千萬]"


def normalize_display_text(text: str) -> str:
    """Normalize on-screen subtitle text so ALL numeric values use Arabic digits & symbols."""
    if not text:
        return text

    masks: list[str] = []

    def _mask(val: str) -> str:
        idx = len(masks)
        masks.append(val)
        return f"\x00M{idx}\x00"

    s = re.sub(r"</?[rgcy]>|\{[^}]+\}", lambda m: _mask(m.group(0)), text)
    for idiom in _PROTECTED_IDIOMS:
        if idiom in s:
            s = s.replace(idiom, _mask(idiom))

    # 1. Full Chinese dates: 二零二六年十二月二十日/號 -> 2026年12月20日
    def _repl_full_date(m: re.Match[str]) -> str:
        y = _parse_cn_int(m.group(1))
        mo = _parse_cn_int(m.group(2))
        d = _parse_cn_int(m.group(3))
        if y is None or mo is None or d is None:
            return m.group(0)
        return f"{y}年{mo}月{d}日"

    s = re.sub(
        r"([零〇一二三四五六七八九]{4})年([一二三四五六七八九十]{1,2})月([一二三四五六七八九十]{1,3})[日號]",
        _repl_full_date,
        s,
    )

    # 2. Month-day ranges: 十二月十四號到十八號 -> 12/14–12/18
    def _repl_md_range(m: re.Match[str]) -> str:
        mo = _parse_cn_int(m.group(1))
        d1 = _parse_cn_int(m.group(2))
        d2 = _parse_cn_int(m.group(3))
        if mo is None or d1 is None or d2 is None:
            return m.group(0)
        return f"{mo}/{d1}–{mo}/{d2}"

    s = re.sub(
        r"([一二三四五六七八九十]{1,2})月([一二三四五六七八九十]{1,3})[日號]?[到至]([一二三四五六七八九十]{1,3})[日號]",
        _repl_md_range,
        s,
    )

    # 3. Month-day: 十二月二十日 -> 12月20日
    def _repl_md(m: re.Match[str]) -> str:
        mo = _parse_cn_int(m.group(1))
        d = _parse_cn_int(m.group(2))
        if mo is None or d is None:
            return m.group(0)
        return f"{mo}月{d}日"

    s = re.sub(
        r"([一二三四五六七八九十]{1,2})月([一二三四五六七八九十]{1,3})[日號]",
        _repl_md,
        s,
    )

    # 4. T+N settlement & Quarters
    s = re.sub(r"T\s*加\s*([一二三四五])", lambda m: f"T+{_CN_DIGIT_MAP[m.group(1)]}", s)
    s = re.sub(r"第([一二三四])季", lambda m: f"Q{_CN_DIGIT_MAP[m.group(1)]}", s)

    # 5. Percentages
    def _repl_pct_bai(m: re.Match[str]) -> str:
        sign = "+" if m.group(1) == "正" else ("-" if m.group(1) == "負" else "")
        n = _parse_cn_number_str(m.group(2))
        return f"{sign}{n}%" if n is not None else m.group(0)

    s = re.sub(rf"(正|負)?百分之({_CN_NUM_CHARS}+)", _repl_pct_bai, s)

    def _repl_pct_pa(m: re.Match[str]) -> str:
        sign = "+" if m.group(1) == "正" else ("-" if m.group(1) == "負" else "")
        n = _parse_cn_number_str(m.group(2))
        return f"{sign}{n}%" if n is not None else m.group(0)

    s = re.sub(rf"(正|負)?({_CN_NUM_CHARS}+)趴", _repl_pct_pa, s)

    def _repl_cheng(m: re.Match[str]) -> str:
        tens = _CN_DIGIT_MAP.get(m.group(1), 0)
        ones = _CN_DIGIT_MAP.get(m.group(2), 0) if m.group(2) else 0
        return f"{tens * 10 + ones}%"

    s = re.sub(r"([一二兩三四五六七八九])成([一二三四五六七八九])?", _repl_cheng, s)

    # 6. Currency: X億美元 / X萬美元 / X美元
    def _repl_usd_scale(m: re.Match[str]) -> str:
        sign = "+" if m.group(1) == "正" else ("-" if m.group(1) == "負" else "")
        n = _parse_cn_number_str(m.group(2))
        scale = m.group(3)
        extra = m.group(4) or ""
        if n is None:
            return m.group(0)
        return sign + "$" + _format_comma_num(n) + scale + extra

    s = re.sub(rf"(正|負)?({_CN_NUM_CHARS}+?)(億|萬)(多)?美元", _repl_usd_scale, s)

    def _repl_usd_plain(m: re.Match[str]) -> str:
        sign = "+" if m.group(1) == "正" else ("-" if m.group(1) == "負" else "")
        n = _parse_cn_number_str(m.group(2))
        if n is None or not re.search(r"[零〇一二兩两三四五六七八九]", m.group(2)):
            return m.group(0)
        return sign + "$" + _format_comma_num(n)

    s = re.sub(rf"(正|負)?({_CN_NUM_CHARS}+)美元", _repl_usd_plain, s)

    # 6b. "$42 億美元" / "-$84.26 億美元" (Arabic amount + Chinese scale + 美元) -> "$42億" / "-$84.26億"
    s = re.sub(r"(\$\d[\d,]*(?:\.\d+)?)\s*(億|萬)\s*(?:美元)?", r"\1\2", s)

    # 6c. Arabic digits directly followed by 趴 -> %
    s = re.sub(r"(\d(?:\.\d+)?)\s*趴", r"\1%", s)

    # 7. Scale numbers without 美元
    def _repl_scale_only(m: re.Match[str]) -> str:
        sign = "+" if m.group(1) == "正" else ("-" if m.group(1) == "負" else "")
        n = _parse_cn_number_str(m.group(2))
        scale = m.group(3)
        extra = m.group(4) or ""
        if n is None:
            return m.group(0)
        return sign + _format_comma_num(n) + scale + extra

    s = re.sub(rf"(正|負)?([零〇一二兩两三四五六七八九十百千點]+)(億|萬)(多)?", _repl_scale_only, s)

    # 8. Signed or unsigned Chinese decimals
    def _repl_cn_dec(m: re.Match[str]) -> str:
        sign = "+" if m.group(1) == "正" else ("-" if m.group(1) == "負" else "")
        n = _parse_cn_number_str(m.group(2))
        return f"{sign}{n}" if n is not None else m.group(0)

    s = re.sub(rf"(正|負)?({_CN_INT_CHARS}+點[零〇一二三四五六七八九]+)", _repl_cn_dec, s)

    # 9. Colloquial shorthand price like 站回四萬七 -> $47,000
    def _repl_shorthand(m: re.Match[str]) -> str:
        val = int(m.group(1)) * 10000 + _CN_DIGIT_MAP[m.group(2)] * 1000
        return "$" + f"{val:,}"

    s = re.sub(r"(\d+)萬([一二三四五六七八九])(?!\w)", _repl_shorthand, s)

    # 10. Ordinals
    def _repl_ordinal(m: re.Match[str]) -> str:
        n = _parse_cn_int(m.group(1))
        return f"第{n}{m.group(2)}" if n is not None else m.group(0)

    s = re.sub(rf"第({_CN_INT_CHARS}+)(次|條|檔|個|大|天|週|年|步|點|項|輪|季)", _repl_ordinal, s)

    # 11. Chinese integers followed by explicit measure words / units
    _UNIT_RE = r"(週|天|日|小時|分鐘|秒|次|項|個|檔|條|件|公斤|倍|元|大|年|月|家|間|筆|張|顆|枚|位|名)"

    def _repl_int_unit(m: re.Match[str]) -> str:
        n = _parse_cn_int(m.group(1))
        return f"{n}{m.group(2)}" if n is not None else m.group(0)

    s = re.sub(rf"({_CN_INT_CHARS}+){_UNIT_RE}", _repl_int_unit, s)

    # 12. Standalone Chinese numerals in clear numeric contexts
    def _repl_ctx_num(m: re.Match[str]) -> str:
        n = _parse_cn_int(m.group(2))
        return f"{m.group(1)}{n}" if n is not None else m.group(0)

    s = re.sub(
        rf"(指數|卡在|只有|只剩|爬到|掉到|降到|剩|前天的|昨天的|今天的|來到|跌破|突破|站回|分數)({_CN_INT_CHARS}+)",
        _repl_ctx_num,
        s,
    )

    # 13. Clean spacing around symbols & units
    s = re.sub(r"(\$[0-9,.]+)\s+(億|萬)", r"\1\2", s)
    s = re.sub(r"(\d)\s+(週|天|日|次|項|檔|公斤|小時|年|月)", r"\1\2", s)
    s = re.sub(r"第\s+(\d)", r"第\1", s)

    for idx, val in enumerate(masks):
        s = s.replace(f"\x00M{idx}\x00", val)
    return s


def build_tts_text(display_text: str) -> str:
    """Convert display subtitle text into 100% unambiguous spoken Mandarin for TTS."""
    if not display_text:
        return display_text

    s = re.sub(r"</?[rgcy]>|\{[^}]+\}", "", display_text)
    s = s.replace("\\N", "，").replace("\n", "，")
    s = s.replace("・", "，").replace("｜", "，").replace("→", "到")

    def _speak_year(y_str: str) -> str:
        return "".join(_CN_DIGITS[int(ch)] for ch in y_str)

    s = re.sub(
        r"(?<![0-9A-Za-z])(20\d{2})[/\-.](\d{1,2})[/\-.](\d{1,2})(?![0-9A-Za-z])",
        lambda m: f"{_speak_year(m.group(1))}年{int_to_mandarin(int(m.group(2)))}月{int_to_mandarin(int(m.group(3)))}日",
        s,
    )
    s = re.sub(
        r"(?<![0-9A-Za-z])(20\d{2})年(\d{1,2})月(\d{1,2})[日號]?",
        lambda m: f"{_speak_year(m.group(1))}年{int_to_mandarin(int(m.group(2)))}月{int_to_mandarin(int(m.group(3)))}日",
        s,
    )
    s = re.sub(r"(?<![0-9A-Za-z])(20\d{2})年", lambda m: f"{_speak_year(m.group(1))}年", s)
    s = re.sub(
        r"(?<![0-9A-Za-z])(\d{1,2})/(\d{1,2})\s*[–—\-~]\s*(\d{1,2})/(\d{1,2})(?![0-9A-Za-z])",
        lambda m: (
            f"{int_to_mandarin(int(m.group(1)))}月{int_to_mandarin(int(m.group(2)))}日到"
            f"{int_to_mandarin(int(m.group(3)))}月{int_to_mandarin(int(m.group(4)))}日"
        ),
        s,
    )
    s = re.sub(
        r"(?<![0-9A-Za-z])(\d{1,2})/(\d{1,2})(?![0-9A-Za-z])",
        lambda m: f"{int_to_mandarin(int(m.group(1)))}月{int_to_mandarin(int(m.group(2)))}日",
        s,
    )

    s = re.sub(r"(?<![0-9A-Za-z])T\s*\+\s*(\d+)", lambda m: f"T加{int_to_mandarin(int(m.group(1)))}", s)
    s = re.sub(r"(?<![0-9A-Za-z])Q([1-4])(?![0-9])", lambda m: f"第{int_to_mandarin(int(m.group(1)))}季", s)

    def _speak_pct(m: re.Match[str]) -> str:
        sign = m.group(1) or ""
        spoken = decimal_str_to_mandarin(m.group(2))
        if sign == "+":
            return f"正百分之{spoken}"
        if sign == "-":
            return f"負百分之{spoken}"
        return f"百分之{spoken}"

    s = re.sub(r"([+-])?\$?(\d+(?:,\d{3})*(?:\.\d+)?)%", _speak_pct, s)

    def _speak_usd_bmk(m: re.Match[str]) -> str:
        sign = m.group(1) or ""
        raw_num = m.group(2).replace(",", "")
        unit = m.group(3).upper()
        prefix = "正" if sign == "+" else ("負" if sign == "-" else "")
        val = float(raw_num)
        if unit == "T":
            return f"{prefix}{decimal_str_to_mandarin(_format_decimal_clean(val))}兆美元"
        if unit == "B":
            yi_val = round(val * 10.0, 4)
            return f"{prefix}{decimal_str_to_mandarin(_format_decimal_clean(yi_val))}億美元"
        if unit == "M":
            exact = round(val * 1_000_000)
            return f"{prefix}{int_to_mandarin(int(exact))}美元"
        if unit == "K":
            exact = round(val * 1_000)
            return f"{prefix}{int_to_mandarin(int(exact))}美元"
        return m.group(0)

    s = re.sub(r"([+-])?\$(\d+(?:,\d{3})*(?:\.\d+)?)\s*([TBMK])(?![0-9A-Za-z])", _speak_usd_bmk, s, flags=re.IGNORECASE)

    def _speak_usd_cn_scale(m: re.Match[str]) -> str:
        sign = m.group(1) or ""
        num = m.group(2)
        scale = m.group(3)
        extra = m.group(4) or ""
        prefix = "正" if sign == "+" else ("負" if sign == "-" else "")
        return f"{prefix}{decimal_str_to_mandarin(num)}{scale}{extra}美元"

    s = re.sub(r"([+-])?\$(\d+(?:,\d{3})*(?:\.\d+)?)\s*(兆|億|萬)(多)?(?:美元)?", _speak_usd_cn_scale, s)

    def _speak_usd_plain(m: re.Match[str]) -> str:
        sign = m.group(1) or ""
        num = m.group(2)
        prefix = "正" if sign == "+" else ("負" if sign == "-" else "")
        return f"{prefix}{decimal_str_to_mandarin(num)}美元"

    s = re.sub(r"([+-])?\$(\d+(?:,\d{3})*(?:\.\d+)?)", _speak_usd_plain, s)

    s = re.sub(r"[+-]?\d+(?:,\d{3})*(?:\.\d+)?", lambda m: decimal_str_to_mandarin(m.group(0)), s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def prepare_dual_track(raw_text: str, custom_sub: str = "") -> tuple[str, str]:
    """Return (display_text, tts_text) from a script line and optional custom subtitle."""
    display = normalize_display_text(custom_sub or raw_text)
    tts_source = normalize_display_text(raw_text)
    tts = build_tts_text(tts_source)
    return display, tts
