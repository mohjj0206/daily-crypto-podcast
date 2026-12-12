"""Deterministic editorial visual direction for free-first cinematic crypto videos.

The director annotates scenes only. It never rewrites, reorders, shortens, or
edits approved narration, numeric claims, subtitles, or mascot dialogue.
"""
import json
import re
from collections import Counter
from pathlib import Path


def _flatten(value, depth=0):
    if depth > 3 or value is None:
        return []
    if isinstance(value, dict):
        result = []
        for key in ("text", "spoken_text", "label", "title", "value", "detail", "description", "name"):
            if value.get(key) is not None:
                result.extend(_flatten(value.get(key), depth + 1))
        return result
    if isinstance(value, (list, tuple)):
        result = []
        for item in value[:24]:
            result.extend(_flatten(item, depth + 1))
        return result
    if isinstance(value, (str, int, float)):
        return [str(value)]
    return []


def _scene_text(scene):
    scene = scene if isinstance(scene, dict) else {}
    fields = (
        "big", "title", "chapter_title", "body", "summary", "text",
        "visual_query", "visual_prompt", "overlay_text", "caption",
        "takeaway", "source", "headline", "quote",
    )
    parts = []
    for key in fields:
        parts.extend(_flatten(scene.get(key)))
    for key in ("lines", "flow_steps", "dialogue", "narration", "highlights", "metrics", "chart_spec", "visual_elements"):
        parts.extend(_flatten(scene.get(key)))
    return " ".join(parts)


def _canonical_layout(scene, text):
    hint = str(
        scene.get("layout") or scene.get("slide_type")
        or scene.get("layout_type") or scene.get("visual_layout") or ""
    ).strip().lower()
    aliases = {
        "timeline_steps": "timeline", "timeline_visual": "timeline",
        "process_flow": "process", "flow": "process",
        "versus": "comparison", "versus_clash": "comparison",
        "versus_split": "comparison", "compare": "comparison",
        "bar_comparison": "comparison",
        "metric_spotlight": "data", "chart_spotlight": "data",
        "metric_cards": "data", "metrics": "data",
        "quote_impact": "quote", "impact_quote": "quote", "hero": "quote",
        "news_highlight": "evidence",
    }
    hint = aliases.get(hint, hint)

    # Treat generic model labels as hints, not immutable instructions. The
    # previous early return made 11/15 evidence and 4/15 comparison labels
    # dominate even when the scene actually contained metric cards or charts.
    has_comparison_sides = any(
        scene.get(key) for key in (
            "left_points", "right_points", "compare_positive", "compare_risk",
        )
    )
    if scene.get("chart") or scene.get("chart_spec") or scene.get("chart_path"):
        return "data"
    # I3：區間圖（冷熱區間 bar）是數據對照——左右兩端是兩個量級數字，
    # 必須走 comparison，否則 visual_direction 會把 build_pages 已指派的
    # comparison 蓋回 evidence（_layout() 優先讀 visual_direction，
    # run 48927549648 的冷熱區間幕因此在渲染路徑上失去巨大數字）。
    range_chart = scene.get("range_chart") or {}
    if len(range_chart.get("zones") or []) >= 2:
        return "comparison"
    if scene.get("flow_steps") or scene.get("steps"):
        return "process"
    if scene.get("events") or scene.get("timeline_events"):
        return "timeline"
    if scene.get("metrics") and not has_comparison_sides:
        return "data"
    if has_comparison_sides:
        return "comparison"
    if re.search(r"(?:19|20)\d{2}年|\d{1,2}月\d{1,2}日|此前|隨後|之後|演進|歷程|時間線", text):
        return "timeline"
    if any(word in text for word in ("流程", "步驟", "如何運作", "首先", "接著", "最後", "資金流向", "運作機制", "費用如何", "傳導機制")):
        return "process"
    if any(word in text for word in ("比較", "對比", "差異", "相較", "優劣", "取決於", " versus ", " vs ")):
        return "comparison"
    if hint in {"timeline", "process", "comparison", "data", "evidence", "quote"}:
        return hint
    if re.search(r"(?:19|20)\d{2}年|\d{1,2}月\d{1,2}日|此前|隨後|之後|演進|歷程|時間線", text):
        return "timeline"
    if any(word in text for word in ("流程", "步驟", "如何運作", "首先", "接著", "最後", "資金流向", "運作機制")):
        return "process"
    if any(word in text for word in ("比較", "對比", "差異", "相較", "優劣", " versus ", " vs ")):
        return "comparison"
    if any(word in text for word in ("來源", "證據", "研究指出", "報告顯示", "數據顯示", "根據")):
        return "evidence"
    if scene.get("lines"):
        return "evidence"
    return "quote"


def _narrative_role(scene, text, index, total):
    explicit = str(scene.get("narrative_role") or "").strip().lower()
    allowed = {"hook", "context", "tension", "mechanism", "evidence", "counterpoint", "payoff"}
    if explicit in allowed:
        return explicit
    if index == 0:
        return "hook"
    if index == total - 1 and total >= 3:
        return "payoff"
    if any(word in text for word in ("然而", "但是", "相反", "反過來", "另一面", "反方", "代價")):
        return "counterpoint"
    if scene.get("flow_steps") or any(word in text for word in ("如何運作", "機制", "流程", "步驟", "原理", "傳導")):
        return "mechanism"
    if any(word in text for word in ("證據", "數據", "研究指出", "報告顯示", "統計", "資料顯示", "百分比")):
        return "evidence"
    if any(word in text for word in ("威脅", "危機", "風險", "衝擊", "崩跌", "攻擊", "突破", "警訊")):
        return "tension"
    if any(word in text for word in ("因此", "代表", "意味", "結論", "未來", "展望", "影響")):
        return "payoff"
    return "context"


_LAYOUT_ROLE = {
    "timeline": "事件演進與時間關係",
    "process": "機制、流程或因果傳導",
    "comparison": "雙方差異與取捨",
    "data": "數據證據與量化變化",
    "evidence": "主張與可追溯證據",
    "quote": "單一核心觀點與情緒焦點",
}
_CAMERA_BY_ROLE = {
    "hook": "slow_zoom_in",
    "context": "pan_left",
    "tension": "slow_zoom_in",
    "mechanism": "parallax",
    "evidence": "pan_up",
    "counterpoint": "slow_zoom_out",
    "payoff": "pan_right",
}
_CAMERA_VARIANTS = {
    "hook": ("slow_zoom_in", "pan_right", "parallax"),
    "context": ("pan_left", "slow_zoom_out", "pan_down"),
    "tension": ("slow_zoom_in", "pan_up", "pan_right"),
    "mechanism": ("parallax", "pan_left", "slow_zoom_in"),
    "evidence": ("pan_up", "slow_zoom_out", "pan_right"),
    "counterpoint": ("slow_zoom_out", "pan_left", "pan_down"),
    "payoff": ("pan_right", "slow_zoom_in", "parallax"),
}

def _camera_motion(role, index):
    choices = _CAMERA_VARIANTS.get(role, ("slow_zoom_in", "pan_left", "parallax"))
    return choices[index % len(choices)]

_BEAT_BY_ROLE = {
    "hook": "cinematic_hook",
    "context": "world_building",
    "tension": "visual_conflict",
    "mechanism": "mechanism_reveal",
    "evidence": "evidence_reveal",
    "counterpoint": "counterpoint_turn",
    "payoff": "cinematic_payoff",
}
_DAILY_LAYOUT = {
    "timeline": "timeline_steps", "process": "process_flow",
    "comparison": "versus_clash", "data": "metric_cards",
    "evidence": "news_highlight", "quote": "impact_quote",
}
_STORY_LAYOUT = {
    "timeline": "timeline", "process": "process",
    "comparison": "comparison", "data": "metrics",
    "evidence": "evidence", "quote": "quote",
}
_REVEAL_BY_LAYOUT = {
    "timeline": "timeline", "process": "process",
    "comparison": "comparison", "data": "data",
    "evidence": "evidence", "quote": "focus",
}


_MEDIA_COMPOSITIONS = {
    "timeline": ("top_band", "split_right", "split_left", "full_bleed"),
    "process": ("split_left", "split_right", "inset", "top_band"),
    "comparison": ("split_left", "split_right", "full_bleed", "inset"),
    "data": ("inset", "top_band", "split_right", "split_left"),
    "evidence": ("full_bleed", "split_right", "split_left", "lower_band"),
    "quote": ("full_bleed", "inset", "lower_band", "split_right"),
}

def _media_composition(layout, index):
    """Choose a content-led frame composition and rotate variants between scenes."""
    choices = _MEDIA_COMPOSITIONS.get(layout, _MEDIA_COMPOSITIONS["quote"])
    return choices[index % len(choices)]

def build_scene_visual_direction(scene, index=0, total=1, pipeline="unknown"):
    """Return a scene-level story, layout, and motion contract."""
    scene = scene if isinstance(scene, dict) else {}
    text = _scene_text(scene)
    layout = _canonical_layout(scene, text)
    role = _narrative_role(scene, text, index, total)
    camera = _camera_motion(role, index)
    return {
        "scene": index + 1,
        "narrative_role": role,
        "narrative_purpose": {
            "hook": "建立懸念並讓觀眾知道本集核心問題",
            "context": "補足事件背景與必要脈絡",
            "tension": "呈現衝突、風險或關鍵變化",
            "mechanism": "把抽象機制拆成可理解的步驟",
            "evidence": "用可核對的數據或來源支撐主張",
            "counterpoint": "呈現反方、限制或替代解釋",
            "payoff": "收束故事並留下核心結論",
        }[role],
        "key_message": str(scene.get("big") or scene.get("title") or scene.get("headline") or "")[:160],
        "visual_type": layout,
        "media_composition": _media_composition(layout, index),
        "layout": (_DAILY_LAYOUT if pipeline == "daily" else _STORY_LAYOUT).get(layout, layout),
        "motion": camera,
        "reveal_motion": _REVEAL_BY_LAYOUT[layout],
        "visual_beat": _BEAT_BY_ROLE[role],
        "motion_intent": {
            "hook": "鏡頭推進，先揭露最有張力的主體",
            "context": "平穩橫移，建立事件空間與背景",
            "tension": "聚焦推進，強調衝突與風險",
            "mechanism": "分層視差，配合步驟逐段解構",
            "evidence": "穩定聚焦，讓數字與證據逐步出現",
            "counterpoint": "拉遠視角，呈現另一面與限制",
            "payoff": "由細節拉回全局，完成敘事收束",
        }[role],
        "visual_asset": ("notebooklm_studio_candidate" if scene.get("notebooklm_slide_path") else "native_visual_or_broll"),
        "visual_asset_policy": "validated_broll_then_notebooklm_studio_then_native",
        "narration_mutated": False,
    }


def apply_visual_direction(scenes, *, pipeline="unknown"):
    """Annotate scenes only and return sequence-level diversity diagnostics."""
    rows = scenes if isinstance(scenes, list) else []
    report = {
        "schema_version": 2,
        "pipeline": str(pipeline or "unknown"),
        "scene_count": len(rows),
        "scenes": [],
        "narration_mutated": False,
        "policy": "metadata_only_no_narration_rewrite_free_first_no_paid_image_generation",
    }
    layouts, roles, motions, compositions = [], [], [], []
    for index, scene in enumerate(rows):
        if not isinstance(scene, dict):
            continue
        direction = build_scene_visual_direction(scene, index, len(rows), pipeline)
        if report["scenes"]:
            previous = report["scenes"][-1]
            if direction["motion"] == previous.get("motion"):
                camera_choices = _CAMERA_VARIANTS.get(
                    direction["narrative_role"], ("slow_zoom_in", "pan_left", "parallax")
                )
                direction["motion"] = next(
                    (camera_choices[(index + offset) % len(camera_choices)]
                     for offset in range(1, len(camera_choices) + 1)
                     if camera_choices[(index + offset) % len(camera_choices)] != previous.get("motion")),
                    direction["motion"],
                )
            if direction["media_composition"] == previous.get("media_composition"):
                composition_choices = _MEDIA_COMPOSITIONS.get(
                    direction["visual_type"], _MEDIA_COMPOSITIONS["quote"]
                )
                direction["media_composition"] = next(
                    (composition_choices[(index + offset) % len(composition_choices)]
                     for offset in range(1, len(composition_choices) + 1)
                     if composition_choices[(index + offset) % len(composition_choices)] != previous.get("media_composition")),
                    direction["media_composition"],
                )
        scene["visual_direction"] = direction
        scene["notebooklm_motion"] = direction["reveal_motion"]
        if not scene.get("motion") or str(scene.get("motion")).lower() == "auto":
            scene["motion"] = direction["motion"]
        if not scene.get("layout") or str(scene.get("layout")).lower() in {"auto", "quote"} and direction["visual_type"] != "quote":
            scene["layout"] = direction["layout"]
        scene["narrative_role"] = direction["narrative_role"]
        scene["visual_beat"] = direction["visual_beat"]
        layouts.append(direction["visual_type"])
        roles.append(direction["narrative_role"])
        motions.append(direction["motion"])
        compositions.append(direction["media_composition"])
        report["scenes"].append(direction)

    repeated = [
        index + 1 for index in range(1, len(layouts))
        if layouts[index] == layouts[index - 1]
    ]
    unique_layouts = len(set(layouts))
    report["diagnostics"] = {
        "unique_layout_count": unique_layouts,
        "layout_variety_ratio": round(unique_layouts / max(1, len(layouts)), 3),
        "layout_counts": dict(Counter(layouts)),
        "narrative_role_counts": dict(Counter(roles)),
        "camera_motion_counts": dict(Counter(motions)),
        "media_composition_counts": dict(Counter(compositions)),
        "consecutive_repeated_composition_scene_numbers": [
            index + 1 for index in range(1, len(compositions))
            if compositions[index] == compositions[index - 1]
        ],
        "consecutive_repeated_layout_scene_numbers": repeated,
        "warnings": (
            ["相鄰場景使用相同版型，應確認是否有必要連續重複。"]
            if repeated else []
        ),
    }
    return report


def write_visual_direction_report(report, path):
    Path(path).write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return str(path)
