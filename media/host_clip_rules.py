"""主播片段規則（Mo 2026-12-24 21:11-21:13 CST 明令寫進程式）。

教訓：2026-12-24 晚上獨立 Shorts 以太喵耳朵忽隱忽現，且閉嘴摸耳機
的聆聽肢體片段配上播報聲，動作與聲音不協調；同片主播片段換偏移
重用、資訊卡來源小字被圖例行遮住。

規則：
1. 隔離名單：耳朵忽隱忽現（ear_flicker）／頭緣不穩
   （head_edge_unstable）／耳機兩耳同側（headphone_ear_wrong）
   的片段隔離不用，選片段時一律排除。片段 metadata 標記
   defects／quarantined，或 clip_id 在 QUARANTINED_CLIP_IDS 內，
   都算隔離。
2. 肢體動作分類：speaking（開口播報）vs listening（閉嘴摸耳機等
   聆聽）。有旁白的段落只准 speaking；listening 只准停頓／轉場
   無旁白段。未分類片段不得配旁白（fail-closed）。
3. 同片主播片段不重複：同一 clip_id 用兩次即不合格，換偏移
   （offset 不同）也算重複。
4. 資訊卡版面：來源小字矩形不得與圖例矩形重疊（遮擋即不合格）。

場景 dict 欄位約定（strict_review_gate 逐幕掃描）：
- host_clip: {clip_id/id/asset_id, action/body_action, defects,
  quarantined, offset}
- narration_text/narration/text/subtitle：有值＝有旁白段
- info_card_layout: {source_rect:[x,y,w,h], legend_rect:[x,y,w,h]}
"""
from __future__ import annotations

SPEAKING = "speaking"
LISTENING = "listening"

# 已知缺陷標記：出現任一即隔離。
QUARANTINE_DEFECTS = frozenset({
    "ear_flicker", "ears_flicker", "ear_disappearing",
    "head_edge_unstable", "head_edge_flicker",
    "headphone_ear_wrong", "both_ears_same_side",
    "耳朵忽隱忽現", "頭緣不穩", "耳機兩耳同側",
})

# 明確隔離的 clip_id（逐幀驗收不合格者登錄於此，選片段排除）。
# 2026-12-24 晚上 Shorts 使用的聽片段耳朵忽隱忽現，待庫盤點後
# 把實際 clip_id 補進來；在補齊前，defects 標記路徑已可擋。
QUARANTINED_CLIP_IDS = frozenset()

_LISTENING_MARKERS = (
    "listening", "listen", "touch_headphone", "touching_headphone",
    "closed_mouth", "聆聽", "摸耳機", "閉嘴",
)
_SPEAKING_MARKERS = (
    "speaking", "speak", "talking", "talk", "presenting",
    "播報", "說話", "開口",
)
_NARRATION_KEYS = ("narration_text", "narration", "anchor_text",
                   "spoken_text", "subtitle", "text")


def clip_id_of(clip) -> str:
    if isinstance(clip, str):
        return clip.strip()
    if not isinstance(clip, dict):
        return ""
    for key in ("clip_id", "id", "asset_id", "filename", "file", "path"):
        value = str(clip.get(key) or "").strip()
        if value:
            return value
    return ""


def clip_defects(clip) -> list:
    if not isinstance(clip, dict):
        return []
    raw = clip.get("defects") or clip.get("defect") or []
    if isinstance(raw, str):
        raw = [raw]
    return [str(d).strip().lower() for d in raw if str(d).strip()]


def is_quarantined(clip) -> bool:
    """耳朵忽隱忽現／頭緣不穩等缺陷片段隔離，選片段排除。"""
    if isinstance(clip, dict) and clip.get("quarantined"):
        return True
    if clip_id_of(clip) in QUARANTINED_CLIP_IDS:
        return True
    return bool(set(clip_defects(clip)) & QUARANTINE_DEFECTS)


def classify_action(clip) -> str:
    """肢體動作分類：speaking／listening／unknown（未分類）。"""
    if not isinstance(clip, dict):
        return "unknown"
    raw = str(clip.get("action") or clip.get("body_action")
              or clip.get("pose") or "").strip().lower()
    if not raw:
        return "unknown"
    if any(marker in raw for marker in _LISTENING_MARKERS):
        return LISTENING
    if any(marker in raw for marker in _SPEAKING_MARKERS):
        return SPEAKING
    return "unknown"


def scene_has_narration(scene) -> bool:
    if not isinstance(scene, dict):
        return False
    if scene.get("has_narration") is not None:
        return bool(scene.get("has_narration"))
    return any(str(scene.get(k) or "").strip() for k in _NARRATION_KEYS)


def select_host_clip(candidates, *, has_narration=True, used_clip_ids=()):
    """選一片段：排除隔離、同片已用；有旁白只選 speaking，
    無旁白（停頓／轉場）才可選 listening。選不到回 None（不硬湊）。"""
    used = {str(u) for u in used_clip_ids}
    for clip in candidates or []:
        cid = clip_id_of(clip)
        if not cid or cid in used or is_quarantined(clip):
            continue
        action = classify_action(clip)
        if has_narration and action != SPEAKING:
            continue
        if not has_narration and action == "unknown":
            continue
        return clip
    return None


def _rect(value):
    try:
        x, y, w, h = (float(v) for v in value)
    except (TypeError, ValueError):
        return None
    return (x, y, x + w, y + h)


def rects_overlap(a, b) -> bool:
    ra, rb = _rect(a), _rect(b)
    if ra is None or rb is None:
        return False
    return ra[0] < rb[2] and rb[0] < ra[2] and ra[1] < rb[3] and rb[1] < ra[3]


def info_card_layout_reasons(scene, index=0) -> list:
    """資訊卡來源小字不得被圖例遮擋。"""
    if not isinstance(scene, dict):
        return []
    layout = scene.get("info_card_layout") or {}
    if not isinstance(layout, dict):
        return []
    source = layout.get("source_rect") or layout.get("source_note_rect")
    legend = layout.get("legend_rect")
    if source and legend and rects_overlap(source, legend):
        return [f"info_card_source_covered_by_legend:scene[{index}]:"
                "來源小字被圖例遮擋（Mo 2026-12-24 版面檢查）"]
    return []


def host_clip_reasons(scenes, pipeline="") -> list:
    """逐幕主播片段檢查：隔離／肢體配旁白／同片重複／來源遮擋。"""
    reasons = []
    seen = {}
    for i, scene in enumerate(scenes or []):
        if not isinstance(scene, dict):
            continue
        reasons += info_card_layout_reasons(scene, i)
        clip = scene.get("host_clip") or scene.get("host_asset")
        if clip is None:
            continue
        cid = clip_id_of(clip)
        label = cid or f"scene[{i}]"
        if is_quarantined(clip):
            reasons.append(
                f"host_clip_quarantined:{pipeline or 'scene'}[{i}]:{label}:"
                "耳朵忽隱忽現／頭緣不穩片段隔離不用（Mo 2026-12-24）")
        action = classify_action(clip)
        if scene_has_narration(scene) and action != SPEAKING:
            reasons.append(
                f"host_clip_action_mismatch:{pipeline or 'scene'}[{i}]:{label}:"
                f"旁白段主播動作={action}，只准 speaking 開口播報，"
                "閉嘴摸耳機聆聽片段不得配播報聲（Mo 2026-12-24）")
        if cid:
            if cid in seen:
                reasons.append(
                    f"host_clip_duplicate_in_video:{pipeline or 'scene'}"
                    f"[{seen[cid]}]+[{i}]:{cid}:同片主播片段重複使用"
                    "（換偏移也算重複，Mo 2026-12-24）")
            else:
                seen[cid] = i
    return reasons
