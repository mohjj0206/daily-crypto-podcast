"""跨節目共用 JSON 分鏡規格與視覺意圖正規化。"""

import re

from media.slide_design import normalize_slide_design

STORYBOARD_VERSION = 4
VISUAL_TYPES = {"broll", "photo", "chart", "infographic", "native"}
COMPOSITIONS = {"side_panel", "full_bleed", "split_panel", "chart_support", "none"}
MOTIONS = {
    "slow_zoom_in", "slow_zoom_out", "pan_left", "pan_right",
    "pan_up", "pan_down", "parallax", "static",
}
DEFAULT_MOTION = "slow_zoom_in"
MOTION_SEQUENCE = ("slow_zoom_in", "pan_left", "slow_zoom_out", "pan_right", "parallax", "pan_up", "pan_down")
MAX_QUERY_LENGTH = 240
MAX_PROMPT_LENGTH = 500
MAX_OVERLAY_LENGTH = 48


def _clean(value, limit):
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    return value[:limit]


def normalize_scene(scene, index, *, fallback_query=""):
    """驗證單一分鏡；模型輸出不完整時以安全預設補齊，不捏造內容。"""
    scene = scene if isinstance(scene, dict) else {}
    visual_type = _clean(scene.get("visual_type"), 24).lower()
    if visual_type not in VISUAL_TYPES:
        visual_type = "broll"
    motion = _clean(scene.get("motion"), 24).lower()
    if motion not in MOTIONS:
        motion = MOTION_SEQUENCE[(max(1, int(index)) - 1) % len(MOTION_SEQUENCE)]
    query = (
        _clean(scene.get("visual_query"), MAX_QUERY_LENGTH)
        or _clean(scene.get("broll_query"), MAX_QUERY_LENGTH)
        or _clean(fallback_query, MAX_QUERY_LENGTH)
    )
    composition = _clean(scene.get("composition"), 24).lower()
    if composition not in COMPOSITIONS:
        composition = (
            "none" if visual_type in ("chart", "native")
            else "side_panel" if visual_type in ("photo", "infographic")
            else "full_bleed"
        )
    prompt = _clean(scene.get("visual_prompt"), MAX_PROMPT_LENGTH)
    overlay = _clean(scene.get("overlay_text"), MAX_OVERLAY_LENGTH)
    emphasis = scene.get("emphasis_words")
    if not isinstance(emphasis, list):
        emphasis = []
    emphasis = [_clean(word, 24) for word in emphasis if _clean(word, 24)][:4]
    try:
        scene_id = int(scene.get("scene_id") or index)
        if scene_id < 1:
            scene_id = index
    except (TypeError, ValueError):
        scene_id = index
    transition = _clean(scene.get("transition") or "fade", 20).lower()
    if transition not in {"fade", "cut", "dissolve", "wipe"}:
        transition = "fade"
    layout = _clean(scene.get("layout"), 32).lower()
    if layout not in {"process_flow", "timeline_steps", "data", "metrics", "evidence", "quote"}:
        layout = ""
    raw_flow_steps = scene.get("flow_steps")
    if not isinstance(raw_flow_steps, list):
        raw_flow_steps = []
    flow_steps = [_clean(step, 80) for step in raw_flow_steps if _clean(step, 80)][:4]
    normalized = {
        "scene_id": scene_id,
        "layout": layout,
        "flow_steps": flow_steps,
        "visual_type": visual_type,
        "composition": composition,
        "visual_query": query,
        "visual_prompt": prompt,
        "motion": motion,
        "overlay_text": overlay,
        "emphasis_words": emphasis,
        "transition": transition,
    }
    if any(key in scene for key in ("layout_type", "highlight_keywords", "visual_elements")):
        design = normalize_slide_design(scene, index)
        normalized.update({
            "layout_type": design["layout_type"],
            "_layout_type_explicit": design["_layout_type_explicit"],
            "highlight_keywords": design["highlight_keywords"],
            "visual_elements": design["visual_elements"],
        })
    return normalized


def normalize_storyboard(slides, *, fallback_query_builder=None):
    """將不同節目傳入的投影片統一成版本化分鏡資料，不改動原始 slide。"""
    normalized = []
    for index, slide in enumerate(slides or [], 1):
        slide = slide if isinstance(slide, dict) else {}
        fallback_query = ""
        if callable(fallback_query_builder):
            try:
                fallback_query = fallback_query_builder(slide)
            except Exception:
                fallback_query = ""
        scene = normalize_scene(slide, index, fallback_query=fallback_query)
        scene["title"] = _clean(slide.get("title") or slide.get("card_title"), 80)
        scene["layout"] = _clean(slide.get("layout"), 40)
        scene["chart"] = _clean(slide.get("chart"), 40)
        normalized.append(scene)
    return {"schema_version": STORYBOARD_VERSION, "scene_count": len(normalized), "scenes": normalized}


def apply_storyboard(slides, *, fallback_query_builder=None):
    """把正規化後欄位回填到投影片，保留原有版型及相容欄位。"""
    storyboard = normalize_storyboard(slides, fallback_query_builder=fallback_query_builder)
    for slide, scene in zip(slides or [], storyboard["scenes"]):
        slide.update(scene)
        slide["broll_query"] = scene["visual_query"]
    return storyboard
