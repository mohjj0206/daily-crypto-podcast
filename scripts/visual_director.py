"""Deterministic scene-level visual direction for Daily and Mini Story.

This layer adds editorial intent and motion metadata only. It never rewrites,
reorders, shortens, or edits approved narration, numeric claims, or subtitles.
"""
import json
import re
from pathlib import Path


def _scene_text(scene):
    scene = scene if isinstance(scene, dict) else {}
    parts = [
        scene.get("big"), scene.get("title"), scene.get("chapter_title"),
        scene.get("visual_query"), scene.get("visual_prompt"),
        *(scene.get("lines") or []),
        *(scene.get("flow_steps") or []),
    ]
    dialogue = scene.get("dialogue") or scene.get("narration") or []
    if isinstance(dialogue, str):
        parts.append(dialogue)
    else:
        for item in dialogue:
            if isinstance(item, dict):
                parts.append(item.get("text") or item.get("spoken_text"))
            elif isinstance(item, (list, tuple)) and item:
                parts.append(item[-1])
            else:
                parts.append(item)
    return " ".join(str(value or "") for value in parts if value)


def _canonical_layout(scene, text):
    hint = str(
        scene.get("layout") or scene.get("slide_type")
        or scene.get("layout_type") or scene.get("visual_layout") or ""
    ).strip().lower()
    aliases = {
        "timeline_steps": "timeline", "timeline_visual": "timeline",
        "process_flow": "process", "flow": "process",
        "versus": "comparison", "versus_clash": "comparison",
        "compare": "comparison", "bar_comparison": "comparison",
        "metric_spotlight": "data", "chart_spotlight": "data",
        "metric_cards": "data",
    }
    hint = aliases.get(hint, hint)
    if hint in {"timeline", "process", "comparison", "data", "evidence", "quote"}:
        return hint
    if scene.get("chart") or scene.get("chart_spec") or scene.get("chart_path") or scene.get("metrics"):
        return "data"
    if re.search(r"(?:19|20)\\d{2}年|\\d{1,2}月\\d{1,2}日|此前|隨後|之後|演進|歷程", text):
        return "timeline"
    if any(word in text for word in ("流程", "步驟", "如何運作", "首先", "接著", "最後", "資金流向")):
        return "process"
    if any(word in text for word in ("比較", "對比", "差異", "相較", "優劣", " versus ", " vs ")):
        return "comparison"
    if scene.get("lines") or scene.get("flow_steps"):
        return "evidence"
    return "quote"


_MOTION_BY_LAYOUT = {
    "timeline": "timeline",
    "process": "process",
    "comparison": "comparison",
    "data": "data",
    "evidence": "evidence",
    "quote": "focus",
}


def build_scene_visual_direction(scene, index=0):
    """Return a non-destructive visual direction contract for one scene."""
    scene = scene if isinstance(scene, dict) else {}
    text = _scene_text(scene)
    layout = _canonical_layout(scene, text)
    role = {
        "timeline": "事件演進與時間關係",
        "process": "機制、流程或因果傳導",
        "comparison": "雙方差異與取捨",
        "data": "數據證據與量化變化",
        "evidence": "主張與可追溯證據",
        "quote": "單一核心觀點與情緒焦點",
    }[layout]
    motion = _MOTION_BY_LAYOUT[layout]
    visual_asset = (
        "notebooklm_studio_page" if scene.get("notebooklm_slide_path")
        else "native_visual_or_broll"
    )
    return {
        "scene": index + 1,
        "narrative_role": role,
        "key_message": str(scene.get("big") or scene.get("title") or "")[:160],
        "visual_type": layout,
        "motion": motion,
        "motion_intent": {
            "timeline": "由左至右揭露事件脈絡",
            "process": "由上至下揭露步驟關係",
            "comparison": "由中央向兩側展開對照",
            "data": "由下而上揭露量化證據",
            "evidence": "以清晰淡入呈現證據畫面",
            "quote": "聚焦核心觀點，避免多餘位移",
        }[layout],
        "visual_asset": visual_asset,
        "narration_mutated": False,
    }


def apply_visual_direction(scenes, *, pipeline="unknown"):
    """Annotate scene metadata only and return a serializable editorial report."""
    rows = scenes if isinstance(scenes, list) else []
    report = {
        "schema_version": 1,
        "pipeline": str(pipeline or "unknown"),
        "scene_count": len(rows),
        "scenes": [],
        "narration_mutated": False,
        "policy": "metadata_only_no_narration_rewrite",
    }
    for index, scene in enumerate(rows):
        if not isinstance(scene, dict):
            continue
        direction = build_scene_visual_direction(scene, index)
        scene["visual_direction"] = direction
        scene["notebooklm_motion"] = direction["motion"]
        # Keep an upstream editorial layout if present; only supply a missing hint.
        if not scene.get("layout") and direction["visual_type"] != "quote":
            scene["visual_direction_layout"] = direction["visual_type"]
        report["scenes"].append(direction)
    return report


def write_visual_direction_report(report, path):
    Path(path).write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\\n",
        encoding="utf-8",
    )
    return str(path)
