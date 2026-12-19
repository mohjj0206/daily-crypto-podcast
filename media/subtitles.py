"""字幕格式、短句斷行與重點揭示時間處理。"""

import html
import re
import unicodedata


SHORT_SUBTITLE_MAX_WIDTH = 12.5
SHORT_SUBTITLE_SHRINK_LIMIT = 15.5
SHORT_SUBTITLE_SHRINK_PERCENT = 88
SHORT_SUBTITLE_SENTENCE_END = re.compile(r"[。！？!?；;\n]+")
SHORT_SUBTITLE_BREAKS = re.compile(r"(?<!\d)[，,、]|[，,、](?!\d)")
SHORT_SUBTITLE_CONNECTORS = re.compile(
    r"但是|不過|然而|因此|所以|同時|而且|此外|另外|接著|反而|因為|如果|"
    r"雖然|並且|可是|但|而|且|或|則"
)
SHORT_SUBTITLE_EDGE_PUNCTUATION = re.compile(
    r"^[，、,。！？!?；;：:]+|[，、,。！？!?；;：:]+$"
)
NUMERIC_CORE_PATTERN = (
    r"(?:NT\$|US\$|USD\$|\$)?[-+]?\d+(?:[,，]\d+)*(?:\.\d+)?%?"
)
NUMERIC_UNIT_PATTERN = (
    r"(?:萬美元|億美元|萬枚|億枚|萬元|億元|美元|美金|美分|"
    r"萬|億|兆|元|枚|顆|倍|點|筆|家|人|次|個|項|位|年|月|週|周|日|天|小時|分鐘|秒)"
)
_CAPTION_TOKEN_RE = re.compile(
    rf"{NUMERIC_CORE_PATTERN}(?:{NUMERIC_UNIT_PATTERN})?"
    r"|[A-Za-z]+(?:[A-Za-z0-9._-]*[A-Za-z0-9])?|.",
    re.IGNORECASE,
)
_NUMERIC_CORE_RE = re.compile(rf"^{NUMERIC_CORE_PATTERN}$", re.IGNORECASE)
_NUMERIC_WITH_UNIT_RE = re.compile(
    rf"^({NUMERIC_CORE_PATTERN})({NUMERIC_UNIT_PATTERN})$",
    re.IGNORECASE,
)
_CAPTION_CONNECTOR_PREFIXES = (
    "但是", "不過", "然而", "因此", "所以", "同時", "而且", "此外",
    "另外", "接著", "反而", "因為", "如果", "雖然", "並且", "可是",
    "只要", "除非", "甚至", "其實", "但", "而", "且", "或", "則",
)
_NO_BREAK_AFTER_NUMERIC_LEAD = ("大約", "總共", "高達", "達到", "超過", "跌破", "突破", "接近", "不到", "約", "近", "達")
_NO_START_PARTICLES = set("的了嗎呢吧啊呀哦喔嘛元萬億枚顆倍點%％")


def _normalize_numeric_commas(text):
    """消除數字群組逗號兩側空白，同時保留原本半形／全形逗號寫法。"""
    return re.sub(r"(?<=\d)\s*([，,])\s*(?=\d)", r"\1", str(text or ""))


def clean_caption_text(text):
    """Remove spoken punctuation while preserving decimal separators and identifiers."""
    value = str(text or "")
    # 防止未經 timeline parser 的來源文字把主持人標記洩漏到字幕。
    # 只移除字幕開頭的角色前綴，不影響正文中的正常冒號與數字格式。
    value = re.sub(r"^\s*(?:(?:男|女)\s*[：:]\s*)+", "", value)
    # Normalize whitespace around numeric grouping punctuation before cleanup.
    value = _normalize_numeric_commas(value)
    cleaned = []
    for index, char in enumerate(value):
        if unicodedata.category(char).startswith("P"):
            previous = value[index - 1] if index else ""
            following = value[index + 1] if index + 1 < len(value) else ""
            # Decimal points, grouping commas, and trailing percent signs are numeric
            # notation, not spoken punctuation; keep them attached to the value.
            numeric_separator = (
                (char in ".,，" and previous.isdigit() and following.isdigit())
                or (char == "%" and previous.isdigit())
            )
            identifier_separator = (
                char in "-_" and previous.isascii() and following.isascii()
                and previous.isalnum() and following.isalnum()
            )
            # 數字正負號不是標點（2026-12-19：「摔破 -2」字幕變「摔破 2」，
            # 意義反轉）：-／+／－／＋ 後接數字一律保留，含中文前綴與句首。
            numeric_sign = char in "-+－＋" and following.isdigit()
            # The full-width Chinese colon is meaningful subtitle punctuation (label/value separator), not disposable noise.
            visible_separator = char == "："
            cleaned.append(char if numeric_separator or identifier_separator or visible_separator or numeric_sign else " ")
        else:
            cleaned.append(char)
    return re.sub(r"\s+", " ", "".join(cleaned)).strip()


def highlight_ass_keywords(text, pattern, primary_colour="&H0024BFFF&", base_colour="&H0000D7FF&"):
    """Wrap complete keyword matches in ASS tags; numeric submatches expand to the whole number."""
    source = str(text or "")
    numeric_token = re.compile(
        r"(?<![A-Za-z0-9])[-+]?(?:(?:NT\$|US\$|USD\$|\$)\s*)?\d[\d,，]*(?:\.\d+)?%?(?![A-Za-z0-9])",
        re.IGNORECASE,
    )
    spans = []
    for match in re.finditer(pattern, source):
        start, end = match.span()
        matched_text = source[start:end]
        if re.fullmatch(r"[-+]?(?:(?:NT\$|US\$|USD\$|\$)\s*)?[\d,.，]+%?", matched_text, re.IGNORECASE):
            for number in numeric_token.finditer(source):
                if number.start() <= start and end <= number.end():
                    start, end = number.span()
                    break
        if end > start:
            spans.append((start, end))

    if not spans:
        return source

    # Expanded decimal submatches can overlap (e.g. 541 and 56 in 541.56).
    # Merge them so the complete value receives exactly one continuous colour tag.
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))

    pieces = []
    cursor = 0
    for start, end in merged:
        pieces.append(source[cursor:start])
        pieces.append(r"{\b1\c" + primary_colour + "}")
        pieces.append(source[start:end])
        pieces.append(r"{\b0\c" + base_colour + "}")
        cursor = end
    pieces.append(source[cursor:])
    return "".join(pieces)


def split_caption_sentences(text):
    """Split spoken subtitle sentences while retaining meaningful full-width Chinese colons."""
    return [
        part.strip()
        for part in re.split(
            r"(?<!\d)[，、,]|[，、,](?!\d)|[。！？；…!?;\n]+",
            _normalize_numeric_commas(text),
        )
        if part.strip()
    ]


def build_caption_lines(text, measure_fn, max_width, *, wrap_fn=None):
    """將同一句口播盡量保留在同一行，不隨意把短句切碎，也絕不切斷數字與單位。"""
    source = _normalize_numeric_commas(text)
    sentences = [
        part.strip()
        for part in re.split(r"[。！？!?；;…\n]+", source)
        if part.strip()
    ]
    if not sentences:
        cleaned = clean_caption_text(source)
        return [cleaned] if cleaned else []

    lines = []
    for sentence in sentences:
        full_cleaned = clean_caption_text(sentence)
        if not full_cleaned:
            continue
        if measure_fn(full_cleaned) <= max_width:
            lines.append(full_cleaned)
            continue

        clauses = [
            clean_caption_text(part)
            for part in re.split(r"(?<!\d)[，、,]|[，、,](?!\d)", sentence)
        ]
        clauses = [clause for clause in clauses if clause]
        if not clauses:
            continue

        packed = []
        current = ""
        for clause in clauses:
            candidate = f"{current} {clause}".strip() if current else clause
            if current and measure_fn(candidate) <= max_width:
                current = candidate
            else:
                if current:
                    packed.append(current)
                current = clause
        if current:
            packed.append(current)

        for chunk in packed:
            if measure_fn(chunk) <= max_width or wrap_fn is None:
                lines.append(chunk)
            else:
                lines.extend(wrap_fn(chunk))
    return [re.sub(r"\s+", " ", line).strip() for line in lines if str(line or "").strip()]

def fmt_ass_t(sec):
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def short_subtitle_visual_width(text):
    return sum(
        1.0
        if unicodedata.east_asian_width(char) in ("F", "W")
        else 0.5
        for char in text
        if char not in "\r\n"
    )


def split_short_subtitle_text(text, max_width=None, shrink_limit=None):
    width_limit = SHORT_SUBTITLE_MAX_WIDTH if max_width is None else max_width
    shrink_at = SHORT_SUBTITLE_SHRINK_LIMIT if shrink_limit is None else shrink_limit
    def trim_edges(value):
        return SHORT_SUBTITLE_EDGE_PUNCTUATION.sub("", value).strip()

    def split_at_midpoint(value):
        candidates = []
        for match in SHORT_SUBTITLE_BREAKS.finditer(value):
            left = trim_edges(value[:match.start()])
            right = trim_edges(value[match.end():])
            if left and right:
                candidates.append(
                    (
                        abs(
                            short_subtitle_visual_width(left)
                            - short_subtitle_visual_width(right)
                        ),
                        0,
                        left,
                        right,
                    )
                )

        for match in SHORT_SUBTITLE_CONNECTORS.finditer(value):
            for boundary in (match.start(), match.end()):
                left = trim_edges(value[:boundary])
                right = trim_edges(value[boundary:])
                if left and right:
                    candidates.append(
                        (
                            abs(
                                short_subtitle_visual_width(left)
                                - short_subtitle_visual_width(right)
                            ),
                            1,
                            left,
                            right,
                        )
                    )

        if candidates:
            _, _, left, right = min(candidates, key=lambda item: item[:2])
            return left, right

        number_spans = [
            (match.start(), match.end())
            for match in re.finditer(
                rf"{NUMERIC_CORE_PATTERN}(?:{NUMERIC_UNIT_PATTERN})?",
                value,
                re.IGNORECASE,
            )
        ]
        boundaries = []
        for boundary in range(1, len(value)):
            if any(start < boundary < end for start, end in number_spans):
                continue
            left = trim_edges(value[:boundary])
            right = trim_edges(value[boundary:])
            if left and right:
                boundaries.append(
                    (
                        abs(
                            short_subtitle_visual_width(left)
                            - short_subtitle_visual_width(right)
                        ),
                        left,
                        right,
                    )
                )
        if not boundaries:
            return value, ""
        _, left, right = min(boundaries, key=lambda item: item[0])
        return left, right

    def split_clause(clause):
        clause = re.sub(r"\s+", " ", trim_edges(clause))
        width = short_subtitle_visual_width(clause)
        if not clause:
            return []
        if width <= shrink_at:
            scale = (
                SHORT_SUBTITLE_SHRINK_PERCENT
                if width > width_limit
                else 100
            )
            return [(clause, scale)]

        left, right = split_at_midpoint(clause)
        if not right:
            return [(clause, SHORT_SUBTITLE_SHRINK_PERCENT)]
        return split_clause(left) + split_clause(right)

    # Split on every spoken punctuation boundary first, then remove the marks.
    # This preserves the speaker's semantic pauses without displaying punctuation.
    chunks = []
    # Normalize spaces around numeric group separators before clause splitting,
    # otherwise "570 ，332" could be split before the cleanup stage sees it.
    source = re.sub(r"(?<=\d)\s*[，,]\s*(?=\d)", "，", str(text or ""))
    clauses = re.split(r"(?<!\d)[，,]|[，,](?!\d)|[、。！？!?；;：:…\\n]+", source)
    for clause in clauses:
        cleaned_clause = clean_caption_text(clause)
        if cleaned_clause:
            chunks.extend(split_clause(cleaned_clause))
    return chunks


def split_caption_by_pixel_width(draw, text, font, max_width):
    """Wrap subtitle text using the actual font metrics; never split numeric+unit tokens or leave orphans."""
    text = clean_caption_text(text)
    tokens = _CAPTION_TOKEN_RE.findall(str(text or ""))
    lines = []
    current = ""

    def width(value):
        if not value:
            return 0
        box = draw.textbbox((0, 0), value, font=font)
        return box[2] - box[0]

    def append_token(token):
        nonlocal current
        if width(token) > max_width:
            # 數值＋單位若整體略超寬度，只允許把單位拆到下一行，數字本體絕不從中截斷。
            unit_match = _NUMERIC_WITH_UNIT_RE.fullmatch(token)
            if unit_match:
                append_token(unit_match.group(1))
                append_token(unit_match.group(2))
                return
            # A numeric token is indivisible: never split a value across two captions.
            if _NUMERIC_CORE_RE.fullmatch(token):
                if current.strip():
                    lines.append(current.strip())
                    current = ""
                lines.append(token)
                return
            if current.strip():
                lines.append(current.strip())
                current = ""
            for char in token:
                candidate = current + char
                if current and width(candidate) > max_width:
                    lines.append(current.strip())
                    current = char
                else:
                    current = candidate
            return
        candidate = current + token
        if current and width(candidate) > max_width:
            if current.strip():
                lines.append(current.strip())
            current = token.lstrip()
        else:
            current = candidate

    for token in tokens:
        append_token(token)
    if current.strip():
        lines.append(current.strip())

    # 若剛好拆成兩行，嘗試在語意自然處做平衡斷行，避免第二行只剩一兩個孤兒字。
    if len(lines) == 2 and all(width(tok) <= max_width for tok in tokens):
        best = None
        for index in range(1, len(tokens)):
            left = "".join(tokens[:index]).strip()
            right = "".join(tokens[index:]).strip()
            if not left or not right:
                continue
            lw = width(left)
            rw = width(right)
            if lw > max_width or rw > max_width:
                continue
            cost = abs(lw - rw)
            if tokens[index - 1].isspace() or tokens[index].isspace():
                cost -= max_width * 0.24
            elif any(right.startswith(prefix) for prefix in _CAPTION_CONNECTOR_PREFIXES):
                cost -= max_width * 0.18
            if right[0] in _NO_START_PARTICLES:
                cost += max_width * 0.30
            if (
                any(left.endswith(lead) for lead in _NO_BREAK_AFTER_NUMERIC_LEAD)
                and _NUMERIC_CORE_RE.match(tokens[index])
            ):
                cost += max_width * 0.22
            if best is None or cost < best[0]:
                best = (cost, [left, right])
        if best is not None:
            return best[1]

    return lines or ([str(text).strip()] if str(text or "").strip() else [])


def validate_caption_widths(draw, lines, font, max_width, *, label="subtitle"):
    """Fail before muxing if any rendered single-line caption exceeds its safe pixel width."""
    checked = []
    overflows = []
    for index, line in enumerate(lines or [], 1):
        value = str(line or "").strip()
        if not value:
            continue
        if "\n" in value or "\r" in value:
            overflows.append({"line": index, "reason": "embedded_line_break", "text": value[:80]})
            continue
        bounds = draw.textbbox((0, 0), value, font=font)
        width = max(0, int(bounds[2] - bounds[0]))
        checked.append(width)
        if width > float(max_width) + 1:
            overflows.append({
                "line": index, "width_px": width,
                "max_width_px": round(float(max_width), 1), "text": value[:80],
            })
    if overflows:
        raise RuntimeError(
            f"{label} 字幕超出安全寬度，拒絕輸出可能裁切的字幕：{overflows[:5]}"
        )
    return {
        "line_count": len(checked),
        "max_line_width_px": max(checked, default=0),
        "safe_width_px": round(float(max_width), 1),
    }


def wrap_by_width(draw, text, font, max_width):
    wrapped_lines = []
    for paragraph in text.split("\n"):
        line = ""
        for ch in paragraph:
            candidate = line + ch
            bbox = draw.textbbox((0, 0), candidate, font=font)
            if line and bbox[2] - bbox[0] > max_width:
                wrapped_lines.append(line)
                line = ch
            else:
                line = candidate
        wrapped_lines.append(line)
    return wrapped_lines


def highlight_key_numbers(text, state=None):
    escaped_text = html.escape(str(text))
    highlight_state = state if state is not None else {"remaining": 3}
    # 以完整語意片語為標示單位，避免只把「200」或「70」染黃，
    # 卻讓「週均線」或「RSI」留在黃色區塊外面。
    important_number_pattern = re.compile(
        r"(?P<money>[-+]?(?:NT\$|US\$|USD\$|\$)\s?[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?:\s?(?:美元|USD))?)"
        r"|(?P<metric_group>(?:恐慌(?:與貪婪)?指數|市場情緒指數|RSI|MVRV(?:\s*Z-Score)?|Z-Score|SOPR|NUPL)\s*[:：]?\s*[+-]?\d+(?:\.\d+)?(?:\s*/\s*100)?%?)"
        r"|(?P<technical_group>(?:[+-]?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:週|日|月|年)?\s*/\s*[+-]?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:週|日|月|年)?|[+-]?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:週|日|月|年)?)(?:均線|線|高點|低點|支撐|壓力))"
        r"|(?P<percent>(?:(?:上漲|下跌|漲幅|跌幅|回撤|報酬率|市占率|增幅|降幅)\s*)?[-+]?\d+(?:,\d{3})*(?:\.\d+)?\s?%)"
        r"|(?P<unit_group>[-+]?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:萬美元|億美元|美元|萬枚|億枚|枚|顆|倍|筆|家|人|次|年|月|週|日))"
    )

    def highlight(match):
        if highlight_state.get("remaining", 0) <= 0:
            return match.group(0)
        # 將完整匹配片語一次包進同一個黃色標籤，不拆開名稱、數值與單位。
        highlight_state["remaining"] -= 1
        return f'<span class="hl">{match.group(0)}</span>'

    return important_number_pattern.sub(highlight, escaped_text)


# ── Playwright 簡報渲染 ──────────────────────────────────────────

def _resolve_reveal_timestamps(reveal_timestamps, node_count, window_sec):
    """將重點揭示點對齊整張投影片的真實口播時長，而非壓縮到短錄影窗口。"""
    if node_count <= 0:
        return []

    window = max(0.0, float(window_sec))
    values = []
    if isinstance(reveal_timestamps, (list, tuple)):
        for item in reveal_timestamps:
            try:
                value = float(item)
            except (TypeError, ValueError):
                continue
            if value >= 0:
                values.append(min(value, window))

    # TTS 時間點包含本頁所有口播句。節點數通常少於句數，因此均勻抽樣
    # 整段口播的時間軸，避免所有重點只在頁面前段出現、後半段長時間靜止。
    if len(values) >= node_count:
        if node_count == 1:
            selected = [values[0]]
        else:
            selected = [
                values[round(index * (len(values) - 1) / (node_count - 1))]
                for index in range(node_count)
            ]
    else:
        # 標記或口播句數不足時，退回整頁均勻揭示；不混接不連續的真實時間點。
        start = min(window * 0.10, 0.5)
        end = max(start, window * 0.88)
        step = (end - start) / (node_count - 1) if node_count > 1 else 0.0
        selected = [start + step * index for index in range(node_count)]

    ordered = []
    last = -1.0
    min_gap = min(0.05, window / max(node_count * 2, 1))
    for value in selected:
        value = min(window, max(float(value), last + min_gap))
        ordered.append(round(value, 3))
        last = value
    return ordered

def validate_caption_timeline(events, expected_start, expected_end, *, tolerance=0.025, allowed_gaps=()):
    """Reject missing, empty, non-finite, overlapping or gapped caption coverage."""
    import math

    expected_start = float(expected_start)
    expected_end = float(expected_end)
    tolerance = max(0.0, float(tolerance))
    if not math.isfinite(expected_start) or not math.isfinite(expected_end):
        raise RuntimeError("字幕同步驗證失敗：預期時間軸不是有限數值。")
    if expected_end <= expected_start:
        raise RuntimeError(
            f"字幕同步驗證失敗：預期區間無效 {expected_start:.3f}-{expected_end:.3f}s。"
        )
    if not events:
        raise RuntimeError("字幕同步驗證失敗：沒有產生任何字幕事件。")

    normalized = []
    for index, event in enumerate(events, 1):
        if not isinstance(event, dict):
            raise RuntimeError(f"字幕同步驗證失敗：第 {index} 個事件格式錯誤。")
        try:
            start = float(event.get("start_seconds", event.get("start")))
            end = float(event.get("end_seconds", event.get("end")))
        except (TypeError, ValueError):
            raise RuntimeError(f"字幕同步驗證失敗：第 {index} 個事件缺少有效時間。")
        text = str(event.get("text") or "").strip()
        if re.match(r"^(?:男|女)\s*[：:]", text):
            raise RuntimeError(
                f"字幕同步驗證失敗：第 {index} 個事件含有不應顯示的主持人標記：{text[:40]!r}"
            )
        if not math.isfinite(start) or not math.isfinite(end) or end <= start or not text:
            raise RuntimeError(
                f"字幕同步驗證失敗：第 {index} 個事件時間或文字無效：{event!r}"
            )
        normalized.append((start, end, index))

    if abs(normalized[0][0] - expected_start) > tolerance:
        raise RuntimeError(
            "字幕同步驗證失敗：字幕起點未對齊實際口播："
            f"{normalized[0][0]:.3f}s != {expected_start:.3f}s。"
        )
    gaps = [(float(a), float(b)) for a, b in (allowed_gaps or ())]
    for previous, current in zip(normalized, normalized[1:]):
        delta = current[0] - previous[1]
        # 宣告過的無字幕區間（如插入的品牌片頭）不是字幕缺口。
        if delta > tolerance and any(
                abs(previous[1] - a) <= tolerance
                and abs(current[0] - b) <= tolerance for a, b in gaps):
            continue
        if abs(delta) > tolerance:
            kind = "缺口" if delta > 0 else "重疊"
            raise RuntimeError(
                f"字幕同步驗證失敗：第 {previous[2]} 與第 {current[2]} 個事件有{kind}："
                f"{delta:+.3f}s。"
            )
    if abs(normalized[-1][1] - expected_end) > tolerance:
        raise RuntimeError(
            "字幕同步驗證失敗：字幕終點未覆蓋實際口播："
            f"{normalized[-1][1]:.3f}s != {expected_end:.3f}s。"
        )
    return {
        "event_count": len(normalized),
        "start_seconds": normalized[0][0],
        "end_seconds": normalized[-1][1],
        "covered_seconds": (normalized[-1][1] - normalized[0][0]
                            - sum(b - a for a, b in gaps)),
    }


def allocate_single_line_caption_events(chunks, start, end, weight_fn=None):
    """Allocate one visible caption line at a time across a spoken interval.

    The renderer owns visual measurement and splitting; every output consumer
    shares this deterministic, contiguous timing allocator.
    """
    clean_chunks = [
        re.sub(r"[\r\n]+", " ", str(chunk or "")).strip()
        for chunk in (chunks or [])
    ]
    clean_chunks = [chunk for chunk in clean_chunks if chunk]
    start = float(start)
    end = float(end)
    if end <= start or not clean_chunks:
        return []
    weights = []
    for chunk in clean_chunks:
        try:
            weight = float(weight_fn(chunk)) if weight_fn else float(len(chunk))
        except (TypeError, ValueError, ZeroDivisionError):
            weight = float(len(chunk))
        weights.append(max(weight, 1.0))
    total = sum(weights)
    cursor = start
    events = []
    for index, (chunk, weight) in enumerate(zip(clean_chunks, weights)):
        next_time = end if index == len(clean_chunks) - 1 else cursor + (end - start) * weight / total
        events.append((chunk, cursor, next_time))
        cursor = next_time
    return events
