"""Deterministic editorial planning for verbatim Mini Story narration.

This module plans visual structure only. It never rewrites narration or invents
metrics, chart values, dates, or evidence.
"""
import re

_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?；;])\s*|\n+")
_NUMBER = re.compile(r"(?<![A-Za-z])[-+]?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|％|USD|美元|BTC|ETH|天|年|月|倍)?", re.I)


def _sentences(dialogue):
    result = []
    for item in dialogue or []:
        text = item.get("text", "") if isinstance(item, dict) else str(item)
        for part in _SENTENCE_SPLIT.split(str(text or "")):
            part = re.sub(r"\[(?:excited|serious|analytical|debate)\]", "", part).strip()
            if len(part) >= 8:
                result.append(part)
    return result


def _visual_phrase(sentence, limit=38):
    """Extract a short, source-verbatim visual phrase without adding facts."""
    text = re.sub(r"\s+", " ", str(sentence or "")).strip(" ，、；：")
    if len(text) <= limit:
        return text
    clauses = [part.strip() for part in re.split(r"[，、；：]", text) if len(part.strip()) >= 4]
    usable = next((part for part in clauses if len(part) <= limit), "")
    if usable:
        return usable
    return text[:limit - 1].rstrip(" ，、；：") + "…"


def _visual_points(sentences):
    if not sentences:
        return []
    if len(sentences) == 1:
        expanded = [
            part.strip() for part in re.split(
                r"(?=首先|接著|其次|最後|然而|另一方面|相反|相比|此後|之後)|[，；]",
                sentences[0],
            ) if len(part.strip()) >= 8
        ]
        if len(expanded) > 1:
            sentences = expanded
    indexes = [0]
    if len(sentences) > 2:
        middle = max(
            range(1, len(sentences) - 1),
            key=lambda i: (
                bool(re.search(r"數據|研究|報告|原因|因此|然而|風險|成本|供給|需求|流入|流出", sentences[i])),
                min(len(sentences[i]), 120),
            ),
        )
        indexes.append(middle)
    if len(sentences) > 1:
        indexes.append(len(sentences) - 1)
    points = []
    for index in sorted(set(indexes)):
        phrase = _visual_phrase(sentences[index])
        if phrase and phrase not in points:
            points.append(phrase)
    return points[:3]


def _classify(text, points):
    if len(points) >= 2 and re.search(r"首先|第一步|接著|其次|最後|再來|流程|步驟|先.*再", text):
        return "process_flow"
    if len(points) >= 2 and re.search(r"相比|相較|對比|另一方面|相反|多頭|空頭|樂觀|悲觀|支持|反對|然而", text):
        return "comparison"
    if len(points) >= 2 and (
        _NUMBER.search(text) or re.search(r"時間軸|此前|之後|同年|隔年|年初|年末|第一階段|第二階段", text)
    ):
        return "timeline_steps" if re.search(r"此前|之後|同年|隔年|年初|年末|第一階段|第二階段|時間軸", text) else "evidence"
    if len(points) >= 2 and re.search(r"數據|研究|報告|統計|鏈上|調查|來源|證據|樣本", text):
        return "evidence"
    return "quote"


def plan_transcript_slide(chapter_title, dialogue, slide_index=1):
    """Create visual-only slide data from existing narration; narration stays untouched."""
    sentences = _sentences(dialogue)
    points = _visual_points(sentences)
    text = " ".join(sentences)
    layout = _classify(text, points)
    chapter = str(chapter_title or "").strip()
    if slide_index <= 1:
        headline = chapter
    else:
        headline = points[0] if points else _visual_phrase(sentences[0] if sentences else chapter, 30)
        if headline == chapter or not headline:
            headline = _visual_phrase(sentences[0] if sentences else chapter, 30)
        # On continuation pages, the headline carries the first visual beat;
        # keep the remaining beats in the body to avoid repeating the same phrase.
        if len(points) >= 3:
            points = points[1:]
    headline = headline or chapter or "本段核心觀察"
    flow_steps = points if layout in {"process_flow", "timeline_steps"} else []
    return {
        "big": headline,
        "chapter_title": chapter,
        "slide_type": layout,
        "layout": layout,
        "lines": points,
        "slide_points": list(points),
        "flow_steps": flow_steps,
        "visual_type": "broll",
        "composition": "side_panel",
        "visual_query": "",
        "visual_prompt": "",
        "motion": "",
        "overlay_text": "",
        "emphasis_words": [],
    }
