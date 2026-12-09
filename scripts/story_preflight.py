"""Pre-TTS structural and editorial contract for Mini Story episodes.

This gate is intentionally deterministic. It catches malformed narration and
obvious storyboard defects before expensive NotebookLM, TTS, browser capture,
or video rendering work begins. Editorial warnings remain advisory.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone


def _text(value):
    if isinstance(value, dict):
        return str(value.get("text") or value.get("spoken_text") or "").strip()
    if isinstance(value, (tuple, list)):
        return str(value[1] if len(value) > 1 else "").strip()
    return str(value or "").strip()


def _role(value):
    if isinstance(value, dict):
        return str(value.get("role") or "").strip()
    if isinstance(value, (tuple, list)) and value:
        return str(value[0] or "").strip()
    return ""


def _dialogue_rows(value):
    return [item for item in (value or []) if _text(item)]


def _spoken_char_count(story):
    total = 0
    total += sum(len(_text(item)) for item in _dialogue_rows(story.get("opening")))
    for slide in story.get("slides") or []:
        if isinstance(slide, dict):
            total += sum(len(_text(item)) for item in _dialogue_rows(slide.get("dialogue")))
    total += sum(len(_text(item)) for item in _dialogue_rows(story.get("closing")))
    return total


def audit_story_preflight(story, *, max_spoken_chars=10000):
    """Return blockers and advisory warnings without mutating the approved script."""
    data = story if isinstance(story, dict) else {}
    slides = data.get("slides") if isinstance(data.get("slides"), list) else []
    blockers = []
    warnings = []
    scenes = []

    def block(code, message, **details):
        blockers.append({"code": code, "message": message, "details": details})

    def warn(code, message, **details):
        warnings.append({"code": code, "message": message, "details": details})

    if not isinstance(story, dict):
        block("story_not_object", "故事資料必須是 JSON 物件。")
    if not str(data.get("topic_title") or "").strip():
        warn("missing_topic_title", "缺少主題標題，將使用既有標題備援。")
    if not slides:
        block("missing_slides", "故事沒有可播報的分幕內容。")

    spoken_chars = _spoken_char_count(data)
    try:
        limit = max(1, int(max_spoken_chars))
    except (TypeError, ValueError):
        limit = 10000
    if spoken_chars <= 0:
        block("empty_narration", "故事沒有可供 TTS 合成的口播內容。")
    if spoken_chars > limit:
        block(
            "pre_tts_character_limit",
            f"口播 {spoken_chars:,} 字超過 TTS 前置上限 {limit:,} 字。",
            spoken_chars=spoken_chars,
            max_spoken_chars=limit,
        )

    layout_sequence = []
    query_sequence = []
    total_scene_chars = 0
    for index, slide in enumerate(slides, 1):
        if not isinstance(slide, dict):
            block("invalid_scene", f"第 {index} 幕不是有效物件。", scene=index)
            continue
        dialogue = _dialogue_rows(slide.get("dialogue"))
        scene_chars = sum(len(_text(item)) for item in dialogue)
        total_scene_chars += scene_chars
        invalid_roles = [
            _role(item) for item in dialogue
            if _role(item) not in {"男", "女", "M", "F"}
        ]
        if not dialogue:
            block("empty_scene_dialogue", f"第 {index} 幕沒有有效旁白。", scene=index)
        if invalid_roles:
            block(
                "invalid_speaker_role",
                f"第 {index} 幕包含無法辨識的主持人角色。",
                scene=index,
                roles=invalid_roles[:4],
            )

        title = str(slide.get("big") or slide.get("title") or "").strip()
        if not title:
            warn("missing_scene_title", f"第 {index} 幕缺少主題式畫面標題。", scene=index)
        layout = str(slide.get("layout") or slide.get("slide_type") or "").strip()
        if layout:
            layout_sequence.append(layout)
        visual_data = slide.get("visual_data") if isinstance(slide.get("visual_data"), dict) else {}
        query = str(
            slide.get("visual_query")
            or visual_data.get("visual_query")
            or slide.get("broll_query")
            or ""
        ).strip()
        if query:
            query_sequence.append(query.casefold())
        else:
            warn(
                "missing_scene_visual_query",
                f"第 {index} 幕缺少明確視覺搜尋詞，將依既有原生動態版型備援。",
                scene=index,
            )
        lines = slide.get("lines") or slide.get("slide_points") or []
        if isinstance(lines, list) and len([item for item in lines if str(item or "").strip()]) > 4:
            warn(
                "dense_visual_copy",
                f"第 {index} 幕視覺文字超過四點，請留意畫面密度。",
                scene=index,
                line_count=len(lines),
            )
        if scene_chars > 1800:
            warn(
                "dense_scene_narration",
                f"第 {index} 幕口播偏長，可能增加單幕字幕與畫面負荷。",
                scene=index,
                spoken_chars=scene_chars,
            )
        scenes.append({
            "scene": index,
            "status": "blocked" if not dialogue or invalid_roles else "passed",
            "spoken_chars": scene_chars,
            "layout": layout,
            "has_visual_query": bool(query),
            "dialogue_count": len(dialogue),
        })

    adjacent_repeats = sum(
        1 for left, right in zip(layout_sequence, layout_sequence[1:])
        if left == right
    )
    if len(layout_sequence) >= 5 and adjacent_repeats / max(1, len(layout_sequence) - 1) >= 0.60:
        warn(
            "repeated_adjacent_layouts",
            "連續分幕版型重複比例偏高，建議增加數據、流程、時間線或比較版型。",
            adjacent_repeat_count=adjacent_repeats,
            layout_count=len(layout_sequence),
        )

    repeated_queries = len(query_sequence) - len(set(query_sequence))
    if repeated_queries:
        warn(
            "repeated_visual_queries",
            "多幕使用相同視覺搜尋詞，可能降低 B-roll 畫面多樣性。",
            repeated_query_count=repeated_queries,
        )

    return {
        "schema_version": 1,
        "status": "failed" if blockers else "passed",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "topic_title": str(data.get("topic_title") or ""),
            "slide_count": len(slides),
            "spoken_chars": spoken_chars,
            "scene_spoken_chars": total_scene_chars,
            "max_spoken_chars": limit,
            "layout_count": len(layout_sequence),
            "unique_layout_count": len(set(layout_sequence)),
            "adjacent_layout_repeat_count": adjacent_repeats,
            "visual_query_count": len(query_sequence),
            "unique_visual_query_count": len(set(query_sequence)),
        },
        "scenes": scenes,
        "blockers": blockers,
        "warnings": warnings,
        "policy": {
            "blockers_stop_before_notebooklm_tts_and_render": True,
            "warnings_are_advisory": True,
            "script_content_is_never_rewritten": True,
        },
    }


def write_story_preflight_report(report, path):
    """Write a stable JSON report atomically for Actions artifacts and diagnosis."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(report or {}, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temporary, path)
    return path
