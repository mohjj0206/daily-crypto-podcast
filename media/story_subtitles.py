"""Mini Story 專用 ASS 字幕建置；不負責影片錄製或輸出。"""

import re
import unicodedata

from PIL import ImageFont


def fmt_ass(seconds):
    seconds = max(0.0, seconds)
    h, r = divmod(seconds, 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def clean_subtitle_text(text, presentation):
    """字幕去除中英文標點；保留 1.25、27.53% 等數字格式。"""
    source = presentation.strip_bracket_tags(
        presentation.sanitize_text(str(text or ""))
    )
    source = re.sub(r"\s+", " ", source).strip()
    cleaned = []
    for index, char in enumerate(source):
        if char == "." and index > 0 and index + 1 < len(source):
            if source[index - 1].isdigit() and source[index + 1].isdigit():
                cleaned.append(char)
                continue
        if char == "%" and index > 0 and source[index - 1].isdigit():
            cleaned.append(char)
            continue
        if unicodedata.category(char).startswith("P"):
            continue
        cleaned.append(char)
    return re.sub(r"\s+", " ", "".join(cleaned)).strip()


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
    """依字型實際寬度切成單行片段；每個片段獨立計時。"""
    font = ImageFont.truetype(media_engine.get_system_font_path(), font_size)
    tokens = re.findall(r"\d+(?:\.\d+)?%?|[A-Za-z]+(?:[A-Za-z0-9._-]*[A-Za-z0-9])?|.", text)
    chunks = []
    current = ""
    for token in tokens:
        # A single long Latin token (URL, ticker, technical identifier) must not
        # bypass the width guard simply because current is empty.
        if font.getlength(token) > max_width:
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
            continue
        candidate = current + token
        if current and font.getlength(candidate) > max_width:
            if current.strip():
                chunks.append(current.strip())
            current = token.strip()
        else:
            current = candidate
    if current.strip():
        chunks.append(current.strip())
    return chunks


def build_ass(events, out_path, *, main_width, main_height, media_engine, presentation, font_size=54, max_width=None, margin_v=72):
    """逐行字幕：同一時間只顯示一行，依口播時長分配每行顯示時間。"""
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {main_width}\nPlayResY: {main_height}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Main,Noto Sans CJK TC,{font_size},&H00FFFFFF,&H00FFFFFF,&H00202838,&H64000000,\n"
        f"-1,0,0,0,100,100,0,0,1,3,1,2,120,120,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    font = ImageFont.truetype(media_engine.get_system_font_path(), font_size)
    lines = []
    max_width = max_width or max(400, main_width - 560)
    for start, end, spoken in events:
        if end <= start:
            continue
        clean = clean_subtitle_text(spoken, presentation)
        if not clean:
            continue
        chunks = split_ass_subtitle(clean, max_width, media_engine, font_size=font_size)
        if not chunks:
            continue
        weights = [max(1.0, font.getlength(chunk)) for chunk in chunks]
        total_weight = sum(weights)
        duration = end - start
        elapsed_weight = 0.0
        line_start = start
        for index, (chunk, weight) in enumerate(zip(chunks, weights)):
            elapsed_weight += weight
            line_end = end if index == len(chunks) - 1 else start + duration * elapsed_weight / total_weight
            if line_end > line_start:
                # Force exact horizontal centering instead of relying only on
                # style defaults; position remains above the platform UI safe area.
                center_x = int(main_width / 2)
                baseline_y = int(main_height - margin_v)
                lines.append(
                    f"Dialogue: 0,{fmt_ass(line_start)},{fmt_ass(line_end)},"
                    f"Main,,0,0,0,,{{\\an2\\pos({center_x},{baseline_y})}}{chunk}"
                )
            line_start = line_end
    if not lines:
        raise ValueError("字幕事件為空，拒絕輸出沒有字幕的影片。")
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(header + "\n".join(lines) + "\n")
    print(f"[Minimal] 逐行字幕完成：{len(lines)} 行；每個時間區間僅一行，已移除標點。")
    return out_path
