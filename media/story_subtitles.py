"""Mini Story 專用 ASS 字幕建置；不負責影片錄製或輸出。"""

import re
from PIL import ImageFont

from media.subtitles import (
    allocate_single_line_caption_events,
    clean_caption_text,
    split_caption_sentences,
)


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
    """依字型實際寬度切成畫面換行片段；不改變原口播事件時間。"""
    font = ImageFont.truetype(media_engine.get_system_font_path(), font_size)
    tokens = re.findall(
        r"(?:NT\$|US\$|USD\$|\$)?[-+]?\d+(?:[,，]\d+)*(?:\.\d+)?%?|"
        r"[A-Za-z]+(?:[A-Za-z0-9._-]*[A-Za-z0-9])?|.",
        text,
    )
    chunks = []
    current = ""
    for token in tokens:
        # A single long Latin token (URL, ticker, technical identifier) must not
        # bypass the width guard simply because current is empty.
        if font.getlength(token) > max_width:
            if re.fullmatch(
                r"(?:NT\$|US\$|USD\$|\$)?[-+]?\d+(?:[,，]\d+)*(?:\.\d+)?%?",
                token,
                re.IGNORECASE,
            ):
                if current.strip():
                    chunks.append(current.strip())
                    current = ""
                # Numeric values are semantic units: keep them intact even if
                # the configured width is temporarily too small.
                chunks.append(token)
                continue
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
    for start, end, spoken in events:
        if float(end) <= float(start):
            continue
        clean = clean_subtitle_text(spoken, presentation)
        if not clean:
            continue
        clauses = [
            clean_caption_text(part)
            for part in split_caption_sentences(str(spoken or ""))
        ]
        chunks = []
        for clause in clauses:
            if clause:
                chunks.extend(
                    split_ass_subtitle(clause, max_width, media_engine, font_size=int(font_size))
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
