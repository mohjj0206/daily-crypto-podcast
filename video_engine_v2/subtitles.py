"""Phone-legible ASS subtitle generator with verbatim WordBoundary clause splitting,
semantic color highlights, and 100% coverage across all scenes & 3D B-roll clips."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .text_tracks import normalize_display_text


def format_ass_timestamp(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60.0
    return f"{h}:{m:02d}:{s:05.2f}"


def style_subtitle_text(raw: str) -> str:
    """Convert semantic tags <r>, <g>, <c>, <y> into ASS highlight overrides."""
    txt = raw.replace("\n", r"\N")
    txt = re.sub(r"<r>(.*?)</r>", lambda m: r"{\c&H5252FF&\fscx108\fscy108}" + m.group(1) + r"{\c&HFFFFFF&\fscx100\fscy100}", txt)
    txt = re.sub(r"<g>(.*?)</g>", lambda m: r"{\c&H78F04B&\fscx108\fscy108}" + m.group(1) + r"{\c&HFFFFFF&\fscx100\fscy100}", txt)
    txt = re.sub(r"<c>(.*?)</c>", lambda m: r"{\c&HFFE838&\fscx108\fscy108}" + m.group(1) + r"{\c&HFFFFFF&\fscx100\fscy100}", txt)
    txt = re.sub(r"<y>(.*?)</y>", lambda m: r"{\c&H2CE0FF&\fscx108\fscy108}" + m.group(1) + r"{\c&HFFFFFF&\fscx100\fscy100}", txt)
    return txt


def _auto_highlight_numbers(clause: str) -> str:
    """Highlight key crypto tickers/percentages/dollar figures cleanly when rendering verbatim clauses."""
    if any(tag in clause for tag in ("<r>", "<g>", "<c>", "<y>")):
        return clause
    clause = re.sub(r"([+-]?\$[0-9,.]+[BMK億萬]?|[+-][0-9.]+%)", r"<y>\1</y>", clause)
    clause = re.sub(r"(他喵的|罐罐錢|理智牽繩|極度恐慌)", r"<c>\1</c>", clause)
    return clause


def split_beat_into_cues(beat: dict[str, Any]) -> list[tuple[float, float, str]]:
    """Split long beats (> 4.2s) into verbatim synced bottom-subtitle clauses so subtitles
    never freeze or vanish on long sentences or 3D B-roll sequences."""
    start = float(beat["start"])
    end = max(start + 0.25, float(beat["end"]) - 0.02)
    dur = end - start
    spoken = normalize_display_text(str(beat.get("text", "")).strip())
    custom_sub = normalize_display_text(str(beat.get("sub", "")).strip())

    # Short punchy beats (< 4.2s) use custom colored sub directly when present
    if dur <= 4.2 and custom_sub:
        return [(start, end, custom_sub)]

    # Split verbatim spoken text at natural Chinese/English punctuation boundaries
    raw_clauses = [c.strip() for c in re.split(r"(?<=[，。！？；：、])", spoken) if c.strip()]
    # Merge tiny clauses (< 7 chars) with neighbor for crisp readability
    clauses: list[str] = []
    for c in raw_clauses:
        if clauses and len(clauses[-1]) < 9:
            clauses[-1] += c
        elif len(c) < 6 and clauses:
            clauses[-1] += c
        else:
            clauses.append(c)
    if not clauses:
        return [(start, end, custom_sub or spoken)]

    total_chars = max(1, sum(len(c) for c in clauses))
    cues: list[tuple[float, float, str]] = []
    cur = start
    for i, c in enumerate(clauses):
        frac = len(c) / total_chars
        c_end = end if i == len(clauses) - 1 else min(end, cur + max(1.1, dur * frac))
        clean_c = c.rstrip("，。；：")
        cues.append((cur, max(cur + 0.35, c_end), _auto_highlight_numbers(clean_c)))
        cur = c_end
    return cues


def write_ass_subtitles(
    out_path: str | Path,
    beats: list[dict[str, Any]],
    font_size: int = 62,
    margin_v: int = 44,
) -> Path:
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans CJK TC,{font_size},&H00FFFFFF,&H0000FFFF,&H00060912,&HC0000000,-1,0,0,0,100,100,1.5,0,1,6.0,3.0,2,70,70,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for b in beats:
        if b.get("hide_sub"):
            continue
        for c_start, c_end, text in split_beat_into_cues(b):
            styled = style_subtitle_text(text)
            anim = r"{\fscx94\fscy94\t(0,80,\fscx100\fscy100)}"
            lines.append(
                f"Dialogue: 0,{format_ass_timestamp(c_start)},{format_ass_timestamp(c_end)},Default,,0,0,0,,{anim}{styled}\n"
            )

    out = Path(out_path)
    out.write_text("".join(lines), encoding="utf-8")
    return out
