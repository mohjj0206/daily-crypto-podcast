"""字幕完整呈現閘門（Mo 2026-12-25 14:21-14:24 CST 明令）。

規則（所有產線）：所有影片全程旁白字幕燒入同步；字幕最上層、
專屬保留區，不被 logo／Credit／火焰字／主播／圖卡擋住，也不擋
臉、素材重點與圖卡內容。火焰大字等強調字只在關鍵幕短暫出現，
不得取代全程字幕。每 10 秒截圖逐張核對字幕存在、完整可讀、
零遮擋，程式閘門擋交付。教訓：比特汪 EP01 火焰字全幕、字幕被
擠掉，公開後被 Mo 抓。

本模組是純函數、無第三方依賴；程式只核對證據結構與幾何，
不代替眼睛：frame_checks 的 subtitle_visible／readable／
occluded 必須由執行者逐張親眼看完每 10 秒截圖後填寫，
未填（null／缺欄）一律 fail-closed。

subtitle_evidence 格式（dict，或 JSON 檔路徑由呼叫端 resolve）：

{
  "duration_seconds": 600,
  "frame_width": 1920, "frame_height": 1080,
  "reserved_zone": [0.02, 0.76, 0.98, 0.99],   # 選填，正規化或 px
  "scenes": [{
     "scene": 1, "start_seconds": 0, "end_seconds": 12,
     "narration_text": "旁白全文", "subtitle_text": "燒入字幕",
     "emphasis": false,                        # 火焰字幕填 true
     "emphasis_text": "火焰大字（emphasis 時）",
     "subtitle_bbox": [x0, y0, x1, y1],        # 正規化 0-1 或 px
     "font_size_px": 48,                       # 或 font_size_ratio
     "line_count": 1,
     "occluders": {"logo": [x0,y0,x1,y1], "credit": [...],
                   "host": [...], "card": [...]}
  }],
  "frame_checks": [{
     "time_seconds": 5, "frame": "frames/t0005.jpg",
     "subtitle_visible": true, "subtitle_readable": true,
     "subtitle_occluded": false
  }]
}

接線：media/strict_review_gate.py 的 strict_review_reasons 納入
本模組理由；bundle_block_reasons 公開時複核 subtitle_evidence，
bundle 無字幕證據（舊產物／呼叫端未傳）公開 fail-closed。
scripts/frame_check_10s.py 產 frame_checks 骨架 JSON，執行者
逐張看完填三欄後併入 subtitle_evidence。
"""
from __future__ import annotations

import re

# 火焰字等強調字上限：幕數占比與時長占比（各線自有閘門可更嚴，
# 如比特汪火焰字 ≤15% 幕數；共用閘門是公開複核的下限標準）。
MAX_EMPHASIS_SCENE_RATIO = 0.25
MAX_EMPHASIS_DURATION_RATIO = 0.20
# 字幕字級下限：相對畫面高度比例（720p 約 17px、1080p 約 26px、
# 直式 1920 約 46px）與絕對下限，取大者。直式下限校準至鎖定
# GROK 版型實際字級 48px（48/1920=0.025，版型 100% 套用不得
# 改字級）；引流 companion 縮放字幕約 30px 仍低於下限被擋。
MIN_FONT_HEIGHT_RATIO = 0.024
MIN_FONT_SIZE_PX = 24
MAX_SUBTITLE_LINES = 2
# 預設字幕專屬保留區（正規化）：底部帶。各線版型不同可在證據或
# 逐幕以 reserved_zone 覆寫（如比特汪 1280x720 的 y 620-692）。
DEFAULT_RESERVED_ZONE = (0.02, 0.76, 0.98, 0.99)
_ZONE_TOLERANCE = 0.015
_OVERLAP_TOLERANCE = 0.002
# 每 10 秒抽幀：相鄰檢查點間隔上限（含取整容差）。
MAX_FRAME_CHECK_GAP_SECONDS = 10.5

_SUBTITLE_KEYS = ("subtitle_text", "subtitle", "burned_subtitle",
                  "subtitle_lines")
_NARRATION_KEYS = ("narration_text", "narration", "anchor_text",
                   "spoken_text", "text")
_EMPHASIS_TEXT_KEYS = ("emphasis_text", "flame_text", "flame")
_PUNCT_RE = re.compile(r"[\s，。；：、！？·・|/\\\-_()（）\[\]「」『』\"'~～…]+")


def _norm_text(value) -> str:
    return _PUNCT_RE.sub("", str(value or "")).lower()


def _first_text(scene, keys) -> str:
    for key in keys:
        value = scene.get(key)
        if isinstance(value, (list, tuple)):
            joined = " ".join(str(v) for v in value if str(v).strip())
            if joined.strip():
                return joined
        elif value is not None and str(value).strip():
            return str(value)
    return ""


def _has_any_key(scene, keys) -> bool:
    return any(key in scene for key in keys)


def is_emphasis_scene(scene) -> bool:
    if not isinstance(scene, dict):
        return False
    if scene.get("emphasis") is True or scene.get("is_emphasis") is True:
        return True
    if str(scene.get("subtitle_mode") or "").strip().lower() in (
            "emphasis", "flame"):
        return True
    if _first_text(scene, _EMPHASIS_TEXT_KEYS):
        return True
    style = str(scene.get("subtitle_style") or scene.get("style") or "")
    return "flame" in style.lower() or "火焰" in style


def _where(scene, index, pipeline="") -> str:
    if isinstance(scene, dict) and scene.get("scene") is not None:
        return f"scene{scene['scene']}"
    if isinstance(scene, dict) and scene.get("id"):
        return str(scene["id"])
    return f"{pipeline}[{index}]" if pipeline else f"scene[{index}]"


def _alignment_ratio(subtitle: str, narration: str) -> float:
    """字幕與旁白對位：字幕二元組出現在旁白的比例。

    字幕常是旁白的濃縮短句，不要求逐字相等；但完全無關的
    字幕（貼錯幕、舊字幕殘留）比例趨近 0，擋下。
    """
    sub, narr = _norm_text(subtitle), _norm_text(narration)
    if not sub or not narr:
        return 0.0
    if sub in narr or narr in sub:
        return 1.0
    if len(sub) < 2:
        return 1.0 if sub in narr else 0.0
    bigrams = [sub[i:i + 2] for i in range(len(sub) - 1)]
    hits = sum(1 for gram in bigrams if gram in narr)
    return hits / len(bigrams)


MIN_ALIGNMENT_RATIO = 0.30
# 逐字覆蓋（Mo 2026-12-25 全程旁白字幕；2026-12-28 下午審計）：
# 對位比例只查「字幕是不是旁白的子集」，重點句濃縮字幕（約旁白
# 一半長）照樣 1.0 通過——今日 Shorts mIZ0hSNpXTg 8 幕字幕覆蓋
# 僅 0.21-0.47 卻公開。改加反向覆蓋：旁白二元組被字幕覆蓋的
# 比例須 >= 0.70。數字寫法容忍：正規化時剔除阿拉伯數字與中文
# 數字字元（百分之五點九四 vs 5.94%、一四八點二六兆 vs 148.26兆
# 視為等價），標點由 _norm_text 剔除；逐字含數字改寫實測覆蓋
# 0.78-0.89，重點句形狀 0.21-0.47，門檻取中間 0.70。
MIN_VERBATIM_COVERAGE = 0.70
_MIN_COVERAGE_NARRATION_LEN = 10
_NUMERAL_RE = re.compile(r"[0-9０-９零一二三四五六七八九十百千萬億點兩]+")


def _coverage_norm(value) -> str:
    return _NUMERAL_RE.sub("", _norm_text(value))


def verbatim_coverage(subtitle: str, narration: str) -> float:
    """旁白被字幕逐字覆蓋的比例（多重集合二元組 recall）。

    旁白太短（正規化後 < 10 字）不判，回 1.0，避免短句誤擋。
    """
    from collections import Counter

    sub, narr = _coverage_norm(subtitle), _coverage_norm(narration)
    if len(narr) < _MIN_COVERAGE_NARRATION_LEN:
        return 1.0
    if not sub:
        return 0.0
    sub_grams = Counter(sub[i:i + 2] for i in range(len(sub) - 1))
    narr_grams = Counter(narr[i:i + 2] for i in range(len(narr) - 1))
    return sum((sub_grams & narr_grams).values()) / sum(narr_grams.values())


def subtitle_text_reasons(scenes, pipeline: str = "",
                          require_all: bool = False) -> list[str]:
    """逐幕字幕非空＋與旁白對位。

    require_all=False（一般 scene 清單）：只查明確帶字幕欄位的幕，
    避免素材清單（assets.json 形狀、無字幕欄）被誤判無字幕。
    require_all=True（subtitle_evidence 逐幕）：每幕都必須有字幕
    （強調幕以 emphasis_text 計）與旁白，缺一即擋。
    """
    reasons = []
    for index, scene in enumerate(scenes or []):
        if not isinstance(scene, dict):
            if require_all:
                reasons.append(
                    f"subtitle_evidence_incomplete:scene[{index}] 不是物件")
            continue
        if not require_all and not _has_any_key(scene, _SUBTITLE_KEYS):
            continue
        where = _where(scene, index, pipeline)
        emphasis = is_emphasis_scene(scene)
        subtitle = _first_text(scene, _SUBTITLE_KEYS)
        narration = _first_text(scene, _NARRATION_KEYS)
        if not subtitle:
            if emphasis and _first_text(scene, _EMPHASIS_TEXT_KEYS):
                continue
            if narration or require_all:
                reasons.append(
                    f"subtitle_missing:{where}:有旁白但無燒入字幕"
                    "（全程旁白字幕不得缺幕）")
            continue
        if require_all and not narration and not emphasis:
            reasons.append(
                f"subtitle_evidence_incomplete:{where}:"
                "缺 narration_text，無法核對字幕與旁白對位")
            continue
        if narration and not emphasis:
            ratio = _alignment_ratio(subtitle, narration)
            if ratio < MIN_ALIGNMENT_RATIO:
                reasons.append(
                    f"subtitle_narration_mismatch:{where}:"
                    f"字幕與旁白對位比例 {ratio:.2f} < "
                    f"{MIN_ALIGNMENT_RATIO}，疑似貼錯幕／舊字幕殘留")
            if require_all:
                coverage = verbatim_coverage(subtitle, narration)
                if coverage < MIN_VERBATIM_COVERAGE:
                    reasons.append(
                        f"subtitle_not_verbatim:{where}:"
                        f"字幕逐字覆蓋旁白比例 {coverage:.2f} < "
                        f"{MIN_VERBATIM_COVERAGE}，重點句濃縮字幕"
                        "不得取代全程旁白字幕（Mo 2026-12-25）")
    return reasons


def _scene_seconds(scene):
    for key in ("duration_seconds", "seconds", "duration"):
        value = scene.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    start, end = scene.get("start_seconds"), scene.get("end_seconds")
    if isinstance(start, (int, float)) and isinstance(end, (int, float)) \
            and end > start:
        return float(end - start)
    return None


def emphasis_reasons(scenes, total_duration_seconds=None,
                     pipeline: str = "") -> list[str]:
    """強調字（火焰字）幕數／時長占比上限，全幕火焰字擋。"""
    rows = [s for s in (scenes or []) if isinstance(s, dict)]
    if not rows:
        return []
    emphasis = [s for s in rows if is_emphasis_scene(s)]
    if not emphasis:
        return []
    reasons = []
    allowed = max(1, int(len(rows) * MAX_EMPHASIS_SCENE_RATIO))
    if len(emphasis) > allowed:
        reasons.append(
            f"subtitle_emphasis_overuse:{pipeline or 'video'}:"
            f"強調字 {len(emphasis)}/{len(rows)} 幕，超過關鍵幕上限 "
            f"{MAX_EMPHASIS_SCENE_RATIO:.0%}（火焰字不得取代全程字幕）")
    total = total_duration_seconds
    if not (isinstance(total, (int, float)) and total > 0):
        durations = [_scene_seconds(s) for s in rows]
        total = sum(d for d in durations if d) \
            if all(durations) else None
    if total:
        emphasis_seconds = sum(
            _scene_seconds(s) or 0 for s in emphasis)
        if emphasis_seconds / total > MAX_EMPHASIS_DURATION_RATIO:
            reasons.append(
                f"subtitle_emphasis_overuse:{pipeline or 'video'}:"
                f"強調字時長 {emphasis_seconds:.1f}/{total:.1f} 秒 "
                f"({emphasis_seconds / total:.0%})，超過上限 "
                f"{MAX_EMPHASIS_DURATION_RATIO:.0%}")
    return reasons


def _normalize_bbox(bbox, frame_width, frame_height):
    """bbox 正規化為 0-1 (x0,y0,x1,y1)；無法判讀回 None。"""
    if isinstance(bbox, dict):
        if all(k in bbox for k in ("x0", "y0", "x1", "y1")):
            values = [bbox["x0"], bbox["y0"], bbox["x1"], bbox["y1"]]
        elif all(k in bbox for k in ("x", "y", "w", "h")):
            values = [bbox["x"], bbox["y"],
                      bbox["x"] + bbox["w"], bbox["y"] + bbox["h"]]
        else:
            return None
    elif isinstance(bbox, (list, tuple)) and len(bbox) == 4:
        values = list(bbox)
    else:
        return None
    try:
        x0, y0, x1, y1 = (float(v) for v in values)
    except (TypeError, ValueError):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    if max(abs(x0), abs(y0), abs(x1), abs(y1)) <= 1.5:
        return (x0, y0, x1, y1)
    if frame_width and frame_height:
        return (x0 / frame_width, y0 / frame_height,
                x1 / frame_width, y1 / frame_height)
    return None


def _overlaps(a, b) -> bool:
    return (min(a[2], b[2]) - max(a[0], b[0]) > _OVERLAP_TOLERANCE
            and min(a[3], b[3]) - max(a[1], b[1]) > _OVERLAP_TOLERANCE)


def _occluder_items(scene):
    items = []
    occluders = scene.get("occluders")
    if isinstance(occluders, dict):
        items += [(str(kind), bbox) for kind, bbox in occluders.items()]
    raw = scene.get("occluder_bboxes")
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict):
                items.append((str(entry.get("kind") or entry.get("type")
                                  or "element"), entry.get("bbox")))
            elif isinstance(entry, (list, tuple)) and len(entry) == 2:
                items.append((str(entry[0]), entry[1]))
    for kind in ("logo", "credit", "host", "card"):
        bbox = scene.get(f"{kind}_bbox")
        if bbox is not None:
            items.append((kind, bbox))
    return items


def _line_count(scene, subtitle: str):
    value = scene.get("line_count")
    if isinstance(value, int) and value > 0:
        return value
    lines = scene.get("lines")
    if isinstance(lines, int) and lines > 0:
        return lines
    if isinstance(lines, (list, tuple)) and lines:
        return len(lines)
    if subtitle:
        return subtitle.count("\n") + 1
    return None


def geometry_reasons(scenes, frame_width=None, frame_height=None,
                     reserved_zone=None, pipeline: str = "",
                     require_all: bool = False) -> list[str]:
    """字幕保留區幾何：bbox 在保留區內、與 logo/Credit/主播/圖卡
    bbox 不重疊、字級下限、行數上限。

    require_all=False 只查帶 subtitle_bbox 的幕；True 時每幕
    （強調幕除外，其 bbox 是火焰字位置另由遮擋檢查）都必須
    提供 bbox／字級／行數，缺幾何證據擋。
    """
    reasons = []
    zone = _normalize_bbox(reserved_zone, frame_width, frame_height) \
        if reserved_zone is not None else DEFAULT_RESERVED_ZONE
    if zone is None:
        return ["subtitle_geometry_missing:reserved_zone 無法判讀"
                "（px 座標須同時提供 frame_width/frame_height）"]
    for index, scene in enumerate(scenes or []):
        if not isinstance(scene, dict):
            continue
        raw_bbox = scene.get("subtitle_bbox") or scene.get("bbox")
        if raw_bbox is None and not require_all:
            continue
        where = _where(scene, index, pipeline)
        if raw_bbox is None:
            if not is_emphasis_scene(scene):
                reasons.append(
                    f"subtitle_geometry_missing:{where}:"
                    "缺 subtitle_bbox，無法核對保留區與遮擋")
            continue
        bbox = _normalize_bbox(raw_bbox, frame_width, frame_height)
        if bbox is None:
            reasons.append(
                f"subtitle_geometry_missing:{where}:"
                "subtitle_bbox 無法判讀（px 座標須提供畫面尺寸）")
            continue
        scene_zone = zone
        if scene.get("reserved_zone") is not None:
            scene_zone = _normalize_bbox(
                scene["reserved_zone"], frame_width, frame_height) or zone
        if not is_emphasis_scene(scene) and (
                bbox[0] < scene_zone[0] - _ZONE_TOLERANCE
                or bbox[1] < scene_zone[1] - _ZONE_TOLERANCE
                or bbox[2] > scene_zone[2] + _ZONE_TOLERANCE
                or bbox[3] > scene_zone[3] + _ZONE_TOLERANCE):
            reasons.append(
                f"subtitle_outside_reserved_zone:{where}:"
                f"字幕 bbox {[round(v, 3) for v in bbox]} 超出專屬"
                f"保留區 {[round(v, 3) for v in scene_zone]}")
        for kind, raw_other in _occluder_items(scene):
            other = _normalize_bbox(raw_other, frame_width, frame_height)
            if other is not None and _overlaps(bbox, other):
                reasons.append(
                    f"subtitle_occluded:{where}:字幕與 {kind} bbox "
                    "重疊（字幕須最上層、零遮擋，版面須避開）")
        subtitle = _first_text(scene, _SUBTITLE_KEYS)
        lines = _line_count(scene, subtitle)
        if lines is None:
            if require_all and not is_emphasis_scene(scene):
                reasons.append(
                    f"subtitle_geometry_missing:{where}:缺 line_count")
        elif lines > MAX_SUBTITLE_LINES:
            reasons.append(
                f"subtitle_too_many_lines:{where}:字幕 {lines} 行，"
                f"上限 {MAX_SUBTITLE_LINES} 行")
        font_px = scene.get("font_size_px") or scene.get("font_size")
        font_ratio = scene.get("font_size_ratio")
        if isinstance(font_ratio, (int, float)) and font_ratio > 0:
            ratio = float(font_ratio)
        elif isinstance(font_px, (int, float)) and font_px > 0 \
                and frame_height:
            ratio = float(font_px) / float(frame_height)
        else:
            ratio = None
        if ratio is None:
            if require_all and not is_emphasis_scene(scene):
                reasons.append(
                    f"subtitle_geometry_missing:{where}:"
                    "缺 font_size_px/font_size_ratio，無法核對字級下限")
        elif ratio < MIN_FONT_HEIGHT_RATIO or (
                isinstance(font_px, (int, float))
                and font_px < MIN_FONT_SIZE_PX):
            reasons.append(
                f"subtitle_font_too_small:{where}:字級比例 "
                f"{ratio:.3f} 低於下限 {MIN_FONT_HEIGHT_RATIO}"
                f"（或 < {MIN_FONT_SIZE_PX}px）")
    return reasons


def _frame_check_rows(evidence):
    for key in ("frame_checks", "frame_check", "checks_10s", "samples"):
        value = evidence.get(key)
        if isinstance(value, list):
            return value
    return None


def frame_check_reasons(frame_checks, duration_seconds,
                        pipeline: str = "") -> list[str]:
    """每 10 秒抽幀證據：欄位齊全、逐張通過、時間覆蓋全片。

    缺證據／欄位未填／任一張字幕不可見不可讀被遮擋／覆蓋有
    缺口，一律擋（fail-closed）。抽幀證據不代替整片看完聽完，
    是字幕專項的逐張核對紀錄。
    """
    if not frame_checks:
        return ["subtitle_frame_check_missing:"
                "缺每 10 秒抽幀字幕證據（frame_checks），"
                "不得宣稱字幕全程存在可讀零遮擋"]
    reasons = []
    times = []
    for index, check in enumerate(frame_checks):
        if not isinstance(check, dict):
            reasons.append(
                f"subtitle_frame_check_incomplete:frame_checks[{index}]"
                " 不是物件")
            continue
        time_value = None
        for key in ("time_seconds", "time", "t", "second"):
            if isinstance(check.get(key), (int, float)):
                time_value = float(check[key])
                break
        if time_value is None:
            reasons.append(
                f"subtitle_frame_check_incomplete:frame_checks[{index}]"
                " 缺 time_seconds")
            continue
        times.append(time_value)
        where = f"t={time_value:g}s"
        frame = (check.get("frame") or check.get("screenshot_evidence")
                 or check.get("screenshot") or check.get("path"))
        if not str(frame or "").strip():
            reasons.append(
                f"subtitle_frame_check_incomplete:{where}:缺截圖證據路徑")
        visible = check.get("subtitle_visible", check.get("visible"))
        readable = check.get("subtitle_readable", check.get("readable"))
        occluded = check.get("subtitle_occluded", check.get("occluded"))
        if visible is None or readable is None or occluded is None:
            reasons.append(
                f"subtitle_frame_check_incomplete:{where}:"
                "subtitle_visible/readable/occluded 未逐張填寫"
                "（未親眼核對不得填通過）")
            continue
        if visible is not True:
            reasons.append(
                f"subtitle_frame_check_failed:{where}:字幕不存在")
        if readable is not True:
            reasons.append(
                f"subtitle_frame_check_failed:{where}:字幕不可讀")
        if occluded is not False:
            reasons.append(
                f"subtitle_frame_check_failed:{where}:字幕被遮擋")
    if times and isinstance(duration_seconds, (int, float)) \
            and duration_seconds > 0:
        ordered = sorted(times)
        if ordered[0] > MAX_FRAME_CHECK_GAP_SECONDS:
            reasons.append(
                f"subtitle_frame_check_coverage_gap:首張檢查在 "
                f"{ordered[0]:g}s，片頭 10 秒內無字幕證據")
        for earlier, later in zip(ordered, ordered[1:]):
            if later - earlier > MAX_FRAME_CHECK_GAP_SECONDS:
                reasons.append(
                    f"subtitle_frame_check_coverage_gap:"
                    f"{earlier:g}s 到 {later:g}s 間隔超過 10 秒")
        if ordered[-1] < duration_seconds - MAX_FRAME_CHECK_GAP_SECONDS:
            reasons.append(
                f"subtitle_frame_check_coverage_gap:末張檢查在 "
                f"{ordered[-1]:g}s，未覆蓋到片尾 "
                f"{duration_seconds:g}s 前 10 秒內")
    return reasons


def extract_subtitle_evidence(container):
    """從 evidence／bundle／manifest dict 取 subtitle_evidence。"""
    if not isinstance(container, dict):
        return None
    for key in ("subtitle_evidence", "subtitle_gate_evidence",
                "subtitles_evidence"):
        value = container.get(key)
        if isinstance(value, dict) and value:
            return value
        if isinstance(value, str) and value.strip():
            return value.strip()
    if _frame_check_rows(container) is not None and (
            "scenes" in container or "duration_seconds" in container):
        return container
    return None


def subtitle_gate_reasons(evidence, pipeline: str = "") -> list[str]:
    """字幕證據彙總閘門；空 list＝通過。缺證據 fail-closed。"""
    if evidence is None or evidence == {} or evidence == "":
        return ["subtitle_evidence_missing:缺字幕證據"
                "（逐幕字幕／保留區幾何／每 10 秒抽幀核對），"
                "不得公開"]
    if isinstance(evidence, str):
        return [f"subtitle_evidence_missing:字幕證據檔未解析：{evidence}"
                "（呼叫端須先 resolve 成 dict）"]
    if not isinstance(evidence, dict):
        return ["subtitle_evidence_missing:字幕證據不是物件"]
    nested = extract_subtitle_evidence(evidence)
    if nested is not None and nested is not evidence:
        return subtitle_gate_reasons(nested, pipeline)
    reasons = []
    duration = None
    for key in ("duration_seconds", "total_duration_seconds", "duration"):
        if isinstance(evidence.get(key), (int, float)) \
                and evidence[key] > 0:
            duration = float(evidence[key])
            break
    if duration is None:
        reasons.append(
            "subtitle_evidence_incomplete:缺 duration_seconds，"
            "無法核對每 10 秒抽幀覆蓋")
    scenes = evidence.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        reasons.append(
            "subtitle_evidence_incomplete:scenes 為空，"
            "沒有逐幕字幕紀錄")
        scenes = []
    frame_width = evidence.get("frame_width") or evidence.get("width")
    frame_height = evidence.get("frame_height") or evidence.get("height")
    reasons += subtitle_text_reasons(scenes, pipeline, require_all=True)
    reasons += emphasis_reasons(scenes, duration, pipeline)
    reasons += geometry_reasons(
        scenes, frame_width, frame_height,
        evidence.get("reserved_zone"), pipeline, require_all=True)
    reasons += frame_check_reasons(
        _frame_check_rows(evidence), duration, pipeline)
    return reasons
