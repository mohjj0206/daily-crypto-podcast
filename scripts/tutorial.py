"""Tutorial-script JSON normalization, dialogue parsing, and cache helpers."""

import json
import os
import re

from presentation import build_tutorial_cards, fit_complete_phrase, sanitize_text, strip_bracket_tags
from scripts.ai_provider import reuse_script_enabled
from scripts.text import normalize_long_term_terms, silence_gap_leaks


TUTORIAL_CACHE_PATH = "cache_last_tutorial_script.json"


def _json_object(raw):
    text = str(raw or "").strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("tutorial response has no JSON object")
    return json.loads(text[start:end + 1])


def _dialogue_lines(narration):
    lines = []
    for raw in str(narration or "").splitlines():
        match = re.match(r"^(男|女)[：:]\s*(.+)", raw.strip())
        if match:
            lines.append({"role": match.group(1), "text": normalize_long_term_terms(match.group(2).strip())})
    return lines


def _tutorial_char_count(sections):
    return sum(len(re.sub(r"\s+", "", section.get("narration", ""))) for section in sections)


def _structured_tutorial_cards(payload, sections, lesson):
    """優先用模型給的完整圖卡。欄位不完整才退回口播分組，且不截半句。"""
    raw_cards = payload.get("cards") if isinstance(payload.get("cards"), list) else []
    cards = []
    for item in raw_cards:
        if not isinstance(item, dict):
            continue
        lines = []
        for line in item.get("lines") or []:
            if not isinstance(line, dict):
                continue
            text = normalize_long_term_terms(str(line.get("text") or "").strip())
            if not text:
                continue
            lines.append({"role": "女" if line.get("role") in ("女", "F") else "男", "text": text})
        title = fit_complete_phrase(item.get("card_title"), 8, 16, "")
        hero = fit_complete_phrase(item.get("hero_stat"), 4, 16, "")
        bullets = []
        for bullet in item.get("bullet_points") or []:
            phrase = fit_complete_phrase(bullet, 8, 22, "")
            if phrase and phrase not in bullets:
                bullets.append(phrase)
        if not title or not hero or len(bullets) < 2 or not lines:
            continue
        cards.append({
            "layout": ("impact", "compare", "steps", "chart")[len(cards) % 4],
            "title": title,
            "headline": hero,
            "myth": strip_bracket_tags(str(item.get("myth") or "先分清概念與實際數據")),
            "truth": hero,
            "steps": bullets[:3],
            "lines": lines,
            "visual_type": item.get("visual_type") or "",
            "composition": (
                item.get("composition")
                if item.get("composition") in {"full_bleed", "split_panel", "chart_support", "none"}
                else "full_bleed"
            ),
            "visual_query": item.get("visual_query") or "",
            "visual_prompt": item.get("visual_prompt") or "",
            "motion": item.get("motion") or "",
            "overlay_text": item.get("overlay_text") or "",
            "emphasis_words": item.get("emphasis_words") if isinstance(item.get("emphasis_words"), list) else [],
            "transition": item.get("transition") or "fade",
            "chart": item.get("chart") if isinstance(item.get("chart"), dict) else {},
            "metrics": item.get("metrics") if isinstance(item.get("metrics"), list) else [],
        })
        if len(cards) == 13:
            cards[-1]["layout"] = "chart"
    if len(cards) >= 8:
        return cards[:30]
    return build_tutorial_cards(sections, lesson)


def _normalize_tutorial(payload, lesson):
    raw_sections = payload.get("sections") if isinstance(payload.get("sections"), list) else []
    raw_sections = [item for item in raw_sections if isinstance(item, dict)][:8]
    fallback_titles = [str(item).strip() for item in (lesson.get("core_concepts") or []) if str(item).strip()]
    if not fallback_titles:
        fallback_titles = [str(lesson.get("title") or "核心概念")]
    if not raw_sections:
        raw_sections.append({"title": fallback_titles[0], "narration": "", "bullets": []})
    sections = []
    for index, item in enumerate(raw_sections):
        title = str(item.get("title") or fallback_titles[index % len(fallback_titles)]).strip()
        narration = silence_gap_leaks(normalize_long_term_terms(str(item.get("narration") or "")))
        bullets = [
            silence_gap_leaks(str(bullet).strip())
            for bullet in (item.get("bullets") or [])
            if silence_gap_leaks(str(bullet).strip())
        ]
        lines = _dialogue_lines(narration)
        if not lines:
            narration = (
                f"男：[analytical]這一點先看{title}。\n"
                "女：[serious]這是結構說明，不是買賣指令。"
            )
            lines = _dialogue_lines(narration)
        sections.append({
            "title": title,
            "bullets": bullets[:4] or [title],
            "narration": narration,
            "lines": lines,
        })
    short_lines = _dialogue_lines(payload.get("short_script"))
    short_script = str(payload.get("short_script") or "")
    if len(short_lines) < 2:
        short_script = (
            "男：這集把原理講完了，完整版在頻道。\n"
            "女：真正重要的是把這集的核心概念用在判讀資訊，而不是照單全收。"
        )
        short_lines = _dialogue_lines(short_script)
    return {
        "ep_id": lesson.get("ep_id") or "EP",
        "series": lesson.get("series") or "",
        "lesson_title": lesson.get("title") or "",
        "title": sanitize_text(payload.get("title") or lesson.get("title") or "系統教學"),
        "structure_version": 4,
        "sections": sections,
        "short_script": short_script,
        "short_lines": short_lines,
        "char_count": _tutorial_char_count(sections),
        "cards": _structured_tutorial_cards(payload, sections, lesson),
        "catchphrases": list(payload.get("catchphrases") or []),
    }


def _load_tutorial_cache():
    if not reuse_script_enabled() or not os.path.exists(TUTORIAL_CACHE_PATH):
        return None
    try:
        with open(TUTORIAL_CACHE_PATH, encoding="utf-8") as handle:
            cached = json.load(handle)
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(cached, dict) or cached.get("structure_version") != 4 or not 1 <= len(cached.get("sections") or []) <= 8:
        return None
    print("[REUSE_SCRIPT] 使用 cache_last_tutorial_script.json，教學稿不呼叫 Gemini。")
    return cached
