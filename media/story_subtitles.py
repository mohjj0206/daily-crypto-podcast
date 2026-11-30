"""Mini Story 專用 ASS 字幕建置；不負責影片錄製或輸出。"""

import re
from PIL import ImageFont


def fmt_ass(seconds):
    seconds = max(0.0, seconds)
    h, r = divmod(seconds, 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def clean_subtitle_text(text, presentation):
    """保留完整口播標點，避免字幕語意邊界在清理階段消失。"""
    source = presentation.strip_bracket_tags(
        presentation.sanitize_text(str(text or ""))
    )
    return re.sub(r"\s+", " ", source).strip()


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
    """依字型實際寬度切成畫面換行片段；不改變原口播事件時間。"""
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


def build_ass(events, out_path, *, main_width, main_height, media_engine, presentation, font_size=54, max_width=None, margin_v=18, max_lines=2):
    """每個 TTS 口播事件維持單一時間區間，超寬文字只做同步換行。"""
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {main_width}\nPlayResY: {main_height}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Main,Noto Sans CJK TC,{font_size},&H00FFFFFF,&H00FFFFFF,&H00202838,&H64000000,\n"
        f"-1,0,0,0,100,100,0,0,1,3,1,2,120,120,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = []
    max_width = max_width or max(400, main_width - 560)
    for start, end, spoken in events:
        if end <= start:
            continue
        clean = clean_subtitle_text(spoken, presentation)
        if not clean:
            continue
        event_font_size = int(font_size)
        chunks = split_ass_subtitle(clean, max_width, media_engine, font_size=event_font_size)
        while max_lines and len(chunks) > int(max_lines) and event_font_size > 28:
            event_font_size = max(28, event_font_size - 2)
            chunks = split_ass_subtitle(clean, max_width, media_engine, font_size=event_font_size)
        if not chunks:
            continue
        # A TTS segment is one semantic utterance. Keep the caption inside its
        # dedicated footer by shrinking only unusually long captions to at most
        # the configured line count; the spoken timing remains unchanged.
        wrapped_text = r"\N".join(chunks)
        if event_font_size != int(font_size):
            wrapped_text = f"{{\\fs{event_font_size}}}" + wrapped_text
        center_x = int(main_width / 2)
        baseline_y = int(main_height - margin_v)
        lines.append(
            f"Dialogue: 0,{fmt_ass(start)},{fmt_ass(end)},"
            f"Main,,0,0,0,,{{\\an2\\pos({center_x},{baseline_y})}}{wrapped_text}"
        )
    if not lines:
        raise ValueError("字幕事件為空，拒絕輸出沒有字幕的影片。")
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(header + "\n".join(lines) + "\n")
    print(f"[Minimal] 語意字幕完成：{len(lines)} 個口播事件；每段保留原標點並以同時換行顯示。")
    return out_path
