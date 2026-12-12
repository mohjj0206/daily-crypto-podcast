"""Mini Story 專用 ASS 字幕建置；不負責影片錄製或輸出。"""

import re
from PIL import ImageFont

from media.subtitles import (
    NUMERIC_CORE_PATTERN,
    NUMERIC_UNIT_PATTERN,
    allocate_single_line_caption_events,
    build_caption_lines,
    clean_caption_text,
    split_caption_sentences,
)

# Q-R3：字幕不斷詞——本集領域詞彙在 token 化時就是單一 token，貪心換行
# 與二段再平衡都只能在詞與詞之間斷句，絕不能把「全市場」切成「全市／場」
#（P 輪 story_short_subs.ass 13.49–16.41s 的實例）。寫在最前面、按長度
# 遞減排列（「實現市值」要先於「市值」匹配，否則短詞先吃掉一半）。
# 這是本集詞表（MVRV／幣圈領域詞），不是通用中文分詞——未列入的詞仍可
# 能在字元處斷開；新增主題時把該集的關鍵詞補進來。
_STORY_PROTECTED_WORDS = (
    "恐慌貪婪指數", "未實現獲利", "未實現虧損", "實現市值", "平均獲利",
    "全市場", "比特幣", "溫度計", "水晶球", "持有者", "流通量", "標準差",
    "熊市", "頂部", "底部", "區間", "趨勢", "復甦", "賣壓", "鏈上",
    "市值", "歷史",
)
_STORY_TOKEN_RE = re.compile(
    "|".join(
        re.escape(word)
        for word in sorted(_STORY_PROTECTED_WORDS, key=len, reverse=True)
    )
    + rf"|{NUMERIC_CORE_PATTERN}(?:{NUMERIC_UNIT_PATTERN})?"
    r"|[A-Za-z]+(?:[A-Za-z0-9._-]*[A-Za-z0-9])?|.",
    re.IGNORECASE,
)
_STORY_NUMERIC_CORE_RE = re.compile(rf"^{NUMERIC_CORE_PATTERN}$", re.IGNORECASE)
_STORY_NUMERIC_WITH_UNIT_RE = re.compile(
    rf"^({NUMERIC_CORE_PATTERN})({NUMERIC_UNIT_PATTERN})$",
    re.IGNORECASE,
)
_STORY_CONNECTOR_PREFIXES = (
    "但是", "不過", "然而", "因此", "所以", "同時", "而且", "此外",
    "另外", "接著", "反而", "因為", "如果", "雖然", "並且", "可是",
    "但", "而", "且", "或", "則",
)
_STORY_NO_START_PARTICLES = set("的了嗎呢吧啊呀哦喔嘛元萬億枚顆倍點%％")


def fmt_ass(seconds):
    seconds = max(0.0, seconds)
    h, r = divmod(seconds, 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def clean_subtitle_text(text, presentation):
    """Remove subtitle punctuation after preserving spoken semantic boundaries."""
    source = presentation.strip_bracket_tags(
        presentation.sanitize_text(str(text or ""))
    )
    return clean_caption_text(source)


def latest_complete_subtitle_end(events, max_duration=60.0):
    """Return the last complete spoken-caption boundary within a duration limit."""
    ends = []
    for event in events or []:
        try:
            _start, end, _spoken = event
            value = float(end)
        except (TypeError, ValueError):
            continue
        if 0 < value <= float(max_duration):
            ends.append(value)
    return max(ends) if ends else None


def split_ass_subtitle(text, max_width, media_engine, font_size=54):
    """依字型實際寬度切成畫面換行片段；保護數字與單位不被拆斷，並避免孤兒字。"""
    font = ImageFont.truetype(media_engine.get_system_font_path(), font_size)
    tokens = _STORY_TOKEN_RE.findall(str(text or ""))
    chunks = []
    current = ""

    def append_token(token):
        nonlocal current
        # A single long Latin token (URL, ticker, technical identifier) must not
        # bypass the width guard simply because current is empty.
        if font.getlength(token) > max_width:
            unit_match = _STORY_NUMERIC_WITH_UNIT_RE.fullmatch(token)
            if unit_match:
                append_token(unit_match.group(1))
                append_token(unit_match.group(2))
                return
            if _STORY_NUMERIC_CORE_RE.fullmatch(token):
                if current.strip():
                    chunks.append(current.strip())
                    current = ""
                # Numeric values are semantic units: keep them intact even if
                # the configured width is temporarily too small.
                chunks.append(token)
                return
            if current.strip():
                chunks.append(current.strip())
                current = ""
            for char in token:
                candidate = current + char
                if current and font.getlength(candidate) > max_width:
                    chunks.append(current.strip())
                    current = char
                else:
                    current = candidate
            return
        candidate = current + token
        if current and font.getlength(candidate) > max_width:
            if current.strip():
                chunks.append(current.strip())
            current = token.lstrip()
        else:
            current = candidate

    for token in tokens:
        append_token(token)
    if current.strip():
        chunks.append(current.strip())

    if len(chunks) == 2 and all(font.getlength(tok) <= max_width for tok in tokens):
        best = None
        for index in range(1, len(tokens)):
            left = "".join(tokens[:index]).strip()
            right = "".join(tokens[index:]).strip()
            if not left or not right:
                continue
            lw = font.getlength(left)
            rw = font.getlength(right)
            if lw > max_width or rw > max_width:
                continue
            cost = abs(lw - rw)
            if tokens[index - 1].isspace() or tokens[index].isspace():
                cost -= max_width * 0.24
            elif any(right.startswith(prefix) for prefix in _STORY_CONNECTOR_PREFIXES):
                cost -= max_width * 0.18
            if right[0] in _STORY_NO_START_PARTICLES:
                cost += max_width * 0.30
            if best is None or cost < best[0]:
                best = (cost, [left, right])
        if best is not None:
            return best[1]

    return chunks


def build_ass(events, out_path, *, main_width, main_height, media_engine, presentation, font_size=54, max_width=None, margin_v=18, max_lines=1, baseline_y=None):
    """共用逐行字幕規格：每個 ASS Dialogue 只顯示一行，依 TTS 口播時長逐行輪播。"""
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {main_width}\nPlayResY: {main_height}\n"
        "WrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Main,Noto Sans CJK TC,{font_size},&H00FFFFFF,&H00FFFFFF,&H00202838,&H64000000,"
        f"-1,0,0,0,100,100,0,0,1,4,2,2,120,120,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = []
    max_width = max_width or max(400, main_width - 560)
    font = ImageFont.truetype(media_engine.get_system_font_path(), int(font_size))
    for start, end, spoken in events:
        if float(end) <= float(start):
            continue
        clean = clean_subtitle_text(spoken, presentation)
        if not clean:
            continue
        spoken_source = presentation.strip_bracket_tags(
            presentation.sanitize_text(str(spoken or ""))
        )
        chunks = build_caption_lines(
            spoken_source,
            font.getlength,
            max_width,
            wrap_fn=lambda chunk: split_ass_subtitle(
                chunk, max_width, media_engine, font_size=int(font_size)
            ),
        )
        timed_chunks = allocate_single_line_caption_events(
            chunks,
            start,
            end,
            weight_fn=lambda chunk: len(presentation.pronounce_for_tts(chunk)),
        )
        center_x = int(main_width / 2)
        event_baseline_y = int(baseline_y) if baseline_y is not None else int(main_height) - int(margin_v)
        for chunk, chunk_start, chunk_end in timed_chunks:
            safe_chunk = re.sub(r"[\r\n]+", " ", chunk).strip()
            if not safe_chunk:
                continue
            lines.append(
                f"Dialogue: 0,{fmt_ass(chunk_start)},{fmt_ass(chunk_end)},"
                f"Main,,0,0,0,,{{\\an2\\q2\\pos({center_x},{event_baseline_y})}}{safe_chunk}"
            )
    if not lines:
        raise ValueError("字幕事件為空，拒絕輸出沒有字幕的影片。")
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(header + "\n".join(lines) + "\n")
    print(f"[Minimal] 共用逐行字幕完成：{len(lines)} 行；每個時間點最多顯示一行。")
    return out_path
