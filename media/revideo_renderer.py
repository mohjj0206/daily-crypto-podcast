"""Production adapter for Revideo's headless, scene-driven renderer."""
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from functools import lru_cache
from pathlib import Path


REVIDEO_RENDERER_VERSION = "revideo-0.11.0-scene-v3"

# H1：最近一次 node 渲染失敗的 stderr 尾段（最後 30 行）。run 48919217824
# 的 R1 是 Revideo 內 throw，Python 端只看到 CalledProcessError、node
# stderr 沒有進任何紀錄。build_minimal_story 把它寫進 preflight 紀錄。
LAST_NODE_ERROR_TAIL = ""


def _text(value, limit=220):
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = "；".join(str(item) for item in value if item is not None)
    if isinstance(value, dict):
        value = value.get("text") or value.get("detail") or value.get("label") or ""
    return " ".join(str(value).split())[:limit]


def _items(value, limit=4):
    result = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict):
            result.append({
                "label": _text(item.get("label") or item.get("title") or item.get("name") or item.get("text"), 48),
                "value": _text(item.get("value") if item.get("value") is not None else item.get("numeric_value"), 64),
                "detail": _text(
                    item.get("detail") or item.get("description")
                    or (item.get("text") if (item.get("label") or item.get("title") or item.get("name")) else ""),
                    110,
                ),
                "title": _text(item.get("title"), 48),
                "time": _text(item.get("time") or item.get("date"), 32),
            })
        else:
            # Plain-string steps are a single heading, not duplicated title/body text.
            result.append({"label": _text(item, 48), "detail": ""})
        if len(result) >= limit:
            break
    return result


def _chart_payload(value):
    if not isinstance(value, dict):
        return {"unit": "", "points": []}
    points = []
    unit = _text(value.get("unit"), 18)
    for item in value.get("points") or value.get("data") or value.get("bars") or []:
        if not isinstance(item, dict):
            continue
        number = item.get("value", item.get("numeric_value", item.get("y")))
        try:
            number = float(number)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(number):
            continue
        points.append({
            "label": _text(item.get("label") or item.get("name") or item.get("x"), 28),
            "value": number,
            "display": _text(
                item.get("display") or item.get("formatted_value")
                or (format(number, "g") + (" " + unit if unit else "")),
                24,
            ),
        })
    return {"unit": unit, "points": points[:5]}


def _layout(scene):
    direction = scene.get("visual_direction") or {}
    layout = str(
        direction.get("layout") or scene.get("layout") or scene.get("layout_type")
        or scene.get("slide_type") or "evidence"
    ).strip().lower()
    # I3：區間圖（冷熱區間 bar）是數據對照，渲染路徑必須是 comparison。
    # visual_direction 在 build_pages 指派之前就算好（_canonical_layout），
    # 曾把 comparison 蓋回 evidence；這裡以場景實際攜帶的 range_chart
    # 為準，不讓任何一層重推導吃掉巨大數字版型。
    range_chart = scene.get("range_chart") or {}
    if isinstance(range_chart, dict) and len(range_chart.get("zones") or []) >= 2:
        return "comparison"
    return layout


# H7（Mo 2026-12-12）：數據段才切投影片，投影片本身就是全幅、背後不放
# B-roll。數據幕的判定：版型是數據對照／文件／新聞／數據／指標／長條圖，
# 或帶 chart_spec（程式圖表）／chart points。其他版型（evidence／process／
# timeline／quote）是場景句：有 B-roll 時全幅放場景、上面不疊簡報卡片。
_DATA_SLIDE_LAYOUT_TOKENS = (
    "comparison", "versus", "document", "news", "data", "metric", "bar", "chart",
)


def _is_data_slide_scene(scene):
    scene = scene if isinstance(scene, dict) else {}
    layout = _layout(scene)
    if any(layout == token or layout.startswith(token) for token in _DATA_SLIDE_LAYOUT_TOKENS):
        return True
    if scene.get("chart_spec"):
        return True
    chart = scene.get("chart")
    if isinstance(chart, dict) and chart.get("points"):
        return True
    return False


def _effective_broll_path(scene_data, broll_path):
    """H7：數據幕不配 B-roll（投影片本身就是全幅、背後不放影片）。
    book_manual 人工素材不受影響（_select_source_media 仍優先取它）。"""
    return None if _is_data_slide_scene(scene_data) else broll_path


def _glyph_width_px(char, font_size):
    """Mirror episode.tsx wrapForBox glyph widths (CJK 1.04x, wide caps 0.9x, A-Z0-9 0.64x, else 0.56x)."""
    if "\u2e80" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff" or "\uff00" <= char <= "\uffef":
        return font_size * 1.04
    if char in "MW@#%":
        return font_size * 0.9
    if char.isascii() and (char.isupper() or char.isdigit()):
        return font_size * 0.64
    return font_size * 0.56


def _estimate_text_width_px(text, font_size):
    return sum(_glyph_width_px(char, font_size) for char in str(text or ""))


def _wrap_line_count(text, font_size, width_px):
    """Greedy line count mirroring wrapForBox soft limit (width - 1.5 * fontSize)."""
    soft = max(font_size * 4, width_px - font_size * 1.5)
    lines = 0
    for paragraph in str(text or "").split("\n"):
        paragraph = " ".join(paragraph.split())
        if not paragraph:
            continue
        lines += 1
        used = 0.0
        for char in paragraph:
            width = _glyph_width_px(char, font_size)
            if used and used + width > soft:
                lines += 1
                used = width
            else:
                used += width
    return lines


def _shorten_at_clause(text, font_size, width_px, max_lines):
    """Shorten text at clause boundaries (；/，/。) until it wraps within max_lines; never append '…'."""
    text = str(text or "").strip()
    if _wrap_line_count(text, font_size, width_px) <= max_lines:
        return text
    parts = [part for part in re.split(r"[；;，,。]", text) if part.strip()]
    for keep in range(len(parts) - 1, 0, -1):
        candidate = "；".join(parts[:keep])
        if _wrap_line_count(candidate, font_size, width_px) <= max_lines:
            return candidate
    candidate = parts[0] if parts else text
    while candidate and _wrap_line_count(candidate, font_size, width_px) > max_lines:
        candidate = candidate[:-1]
    return candidate


def _fit_title_to_box(title_text):
    """J-R2: comparison/data titles must fit the 1580px title box in at most 2 lines."""
    size = 36 if len(title_text) > 36 else 42 if len(title_text) > 28 else 48 if len(title_text) > 18 else 58
    if _wrap_line_count(title_text, size, 1580) > 2:
        return _shorten_at_clause(title_text, 36, 1580, 2)
    return title_text


def _fit_comparison_detail(items):
    """J-R2: a comparison card's joined detail must wrap within 2 lines at 42px in a 648px inner box."""
    items = [str(item) for item in (items or []) if str(item).strip()]
    while items and _wrap_line_count("\n".join(items), 42, 648) > 2:
        if len(items) > 1:
            items = items[:-1]
        else:
            items = [_shorten_at_clause(items[0], 42, 648, 2)]
            break
    return items


def _scene_payload(scene, duration, media_path=None, reveal_seconds=None, media_role="native"):
    scene = scene if isinstance(scene, dict) else {}
    design = scene.get("visual_elements") if isinstance(scene.get("visual_elements"), dict) else {}
    layout = _layout(scene)
    lines = scene.get("lines") or scene.get("highlights") or []
    body = scene.get("body") or scene.get("summary") or scene.get("takeaway") or lines
    cards = design.get("cards") or design.get("bars") or scene.get("metrics") or scene.get("ticker_items") or scene.get("cards") or []
    if not cards and design.get("value") is not None:
        cards = [{
            "label": design.get("label") or design.get("name") or "核心指標",
            "value": design.get("value"),
            "detail": "；".join(str(item) for item in (
                design.get("period"), design.get("comparison_label"), design.get("comparison_value"),
                design.get("context"),
            ) if item),
        }]
    steps = design.get("steps") or scene.get("flow_steps") or scene.get("steps") or []
    events = design.get("events") or scene.get("events") or scene.get("timeline_events") or []
    if not steps and ("process" in layout or "timeline" in layout) and isinstance(lines, list):
        steps = lines
    if not events and "timeline" in layout:
        events = steps
    if "process" in layout and steps:
        # 流程卡片直接用 scene.steps 渲染，不走疊層計畫的密度上限：
        # 總覽頁曾一次出現 6 個數字（日期＋EP02＋冷熱區間）。同一規則套到
        # steps（標題先計、依序保留、超標整列捨去），數字仍留在口播裡。
        # 同時最多 3 張卡片：4 張時卡寬 370px、42px 下標題只剩約 6 字一行，
        # 流程句一定被截斷；3 張卡寬 470px，標題可用 3 行才放得下。
        from media.slide_overlay_plan import cap_process_steps
        title_text = scene.get("title") or scene.get("big") or scene.get("chapter_title") or ""
        steps = cap_process_steps(title_text, steps)
    left = (
        design.get("left_points") or design.get("left") or scene.get("left_points")
        or ([scene.get("compare_positive")] if scene.get("compare_positive") else [])
    )
    right = (
        design.get("right_points") or design.get("right") or scene.get("right_points")
        or ([scene.get("compare_risk")] if scene.get("compare_risk") else [])
    )
    if isinstance(lines, list) and len(lines) >= 2:
        # A two-point comparison is a valid left/right pair; do not populate
        # only the left card and leave the right container as generic filler.
        if not left and not right:
            split_at = max(1, (len(lines) + 1) // 2)
            left, right = lines[:split_at], lines[split_at:]
        elif not left:
            left = lines[:2]
        elif not right and len(lines) >= 4:
            right = lines[2:4]
    # H6：數據對照版型的巨大數字與結論橫條（InvestorsTW 規格）。
    # range_chart 來自草稿（build_pages／_normalize_story 保留）。
    range_chart = scene.get("range_chart") or design.get("range_chart") or {}
    left_big_number = ""
    right_big_number = ""
    conclusion_bar = ""
    if "comparison" in layout and isinstance(range_chart, dict):
        left_big_number = _text(range_chart.get("edge_left"), 24)
        right_big_number = _text(range_chart.get("edge_right"), 24)
        zones = range_chart.get("zones") or []
        zone_labels = [_text(zone.get("label"), 24) for zone in zones if isinstance(zone, dict)]
        if zone_labels:
            conclusion_bar = _text(" ｜ ".join(zone_labels), 120)
    # H6：文件版型的逐段內容（每段一段文字＋出現時間），Revideo 以藍底
    # 逐段亮起；news 版型共用同一結構（標題＋照片＋內文）。
    paragraphs = []
    if layout in ("document", "news"):
        source_lines = [line for line in (lines if isinstance(lines, list) else []) if str(line).strip()][:4]
        for index, line in enumerate(source_lines):
            if reveal_seconds and index < len(reveal_seconds):
                reveal_at = float(reveal_seconds[index])
            else:
                reveal_at = round(duration * (index + 1) / (len(source_lines) + 1), 2)
            paragraphs.append({"text": _text(line, 120), "revealAt": reveal_at})
    supporting_source = design.get("supporting_points")
    if not supporting_source:
        supporting_source = [value for value in (design.get("excerpt"), design.get("takeaway")) if value]
    if not supporting_source:
        supporting_source = scene.get("highlights") or scene.get("lines") or scene.get("source_sections") or []
    direction = scene.get("visual_direction") or {}
    manual_media = scene.get("_book_manual_media") or {}
    overlay = None
    full_frame_media = False
    if media_role in ("broll", "book_manual"):
        if media_role == "broll":
            # H7（Mo 2026-12-12）：場景句全幅放場景——B-roll 上面不再疊標題／
            # 重點／節拍卡片。字幕由後端 ffmpeg 燒錄，不在 Revideo 疊層裡。
            # Revideo 端以 fullFrameMedia 跳過 fallbackOverlay（見 episode.tsx），
            # 否則 overlay=None 會被補一個標題卡。
            full_frame_media = True
        else:
            # 文字疊層（標題、重點、逐句口播重點）在 Python 端先排版與配時，
            # Revideo 只負責照計畫繪製，版面遙測也驗證同一份計畫。
            from media.slide_overlay_plan import build_overlay_plan
            # P 輪：全幅釘選影片窗口內只留標題列——把第一個影片窗口的結束
            # 秒數傳進疊層計畫，投影片底板與逐句重點延到窗口結束才出現；
            # O 輪就是底板從開場就蓋住影片，宣稱 95 秒只看得見約 24 秒。
            _full_bg_until = None
            if str(manual_media.get("position") or "") == "full_background":
                _windows = manual_media.get("windows") or []
                if _windows:
                    try:
                        _full_bg_until = float((_windows[0] or {}).get("end") or 0.0) or None
                    except (TypeError, ValueError):
                        _full_bg_until = None
            overlay = build_overlay_plan(
                title=scene.get("title") or scene.get("big") or scene.get("chapter_title") or "本集重點",
                points=lines if isinstance(lines, (list, tuple)) else [],
                body=_text(body, 220),
                duration=duration,
                media_role=media_role,
                composition=direction.get("media_composition") or scene.get("media_composition") or "full_bleed",
                manual_position=manual_media.get("position") or "right",
                narration_segments=scene.get("_narration_segments"),
                reveal_seconds=reveal_seconds,
                role=direction.get("narrative_role") or scene.get("narrative_role") or "",
                overlay_mode=scene.get("overlay_mode") or "",
                full_background_video_until=_full_bg_until,
            )
    # J-R2：標題與 comparison 卡片的像素預算（與 episode.tsx wrapForBox
    # 同一字寬模型）。標題超過 1580px／2 行時在子句邊界截短；comparison
    # 卡片的合併內文超過 42px／2 行時先捨棄後面的點、再截短首點——
    # 絕不讓渲染端被迫以「…」截斷。
    title_text = _text(scene.get("title") or scene.get("big") or scene.get("chapter_title") or "本集重點", 64)
    title_text = _fit_title_to_box(title_text)
    left_items = [_text(item, 90) for item in left[:3]] if isinstance(left, list) else []
    right_items = [_text(item, 90) for item in right[:3]] if isinstance(right, list) else []
    if "comparison" in layout or "versus" in layout:
        left_items = _fit_comparison_detail(left_items)
        right_items = _fit_comparison_detail(right_items)
    return {
        "overlay": overlay,
        "fullFrameMedia": full_frame_media,
        "manualWindows": [
            {
                "start": round(float(row.get("start") or 0.0), 3),
                "end": round(float(row.get("end") or 0.0), 3),
                "motion": str(row.get("motion") or "evidence"),
            }
            for row in (manual_media.get("windows") or []) if isinstance(row, dict)
        ],
        "manualGapFill": bool(manual_media.get("gap_fill")),
        "title": title_text,
        "body": _text(body, 220),
        "layout": layout,
        "role": _text(direction.get("narrative_role") or scene.get("narrative_role"), 32),
        "motion": _text(direction.get("motion") or scene.get("motion"), 32),
        "revealMotion": _text(direction.get("reveal_motion") or scene.get("reveal_motion"), 32),
        "visualBeat": _text(direction.get("visual_beat") or scene.get("visual_beat"), 48),
        "mediaRole": media_role,
        "mediaComposition": _text(direction.get("media_composition") or scene.get("media_composition") or "full_bleed", 24),
        "source": _text(design.get("source") or scene.get("source") or scene.get("source_name"), 90),
        "quote": _text(
            design.get("quote") or design.get("headline") or scene.get("quote")
            or scene.get("headline") or body, 220
        ),
        "supporting": _items(supporting_source, 4),
        "cards": _items(cards),
        "chart": _chart_payload(scene.get("chart")),
        "chartPath": str(scene.get("chart_path") or ""),
        "steps": _items(steps, 3),
        "events": _items(events),
        "left": left_items,
        "right": right_items,
        "leftBigNumber": left_big_number,
        "rightBigNumber": right_big_number,
        "conclusionBar": conclusion_bar,
        "paragraphs": paragraphs,
        "leftTitle": _text(design.get("left_title") or scene.get("compare_positive_label") or "支持論點", 48),
        "rightTitle": _text(design.get("right_title") or scene.get("compare_risk_label") or "反方檢驗", 48),
        "media": media_path or "",
        "mediaType": _media_type(media_path),
        "manualMediaStart": round(float((scene.get("_book_manual_media") or {}).get("start_seconds") if (scene.get("_book_manual_media") or {}).get("start_seconds") is not None else float((scene.get("_book_manual_media") or {}).get("start_fraction") or 0) * float(duration)), 3),
        "manualMediaDuration": round(float((scene.get("_book_manual_media") or {}).get("duration_seconds") or 8), 3),
        "manualMediaPosition": str((scene.get("_book_manual_media") or {}).get("position") or "right"),
        "manualMediaMotion": str((scene.get("_book_manual_media") or {}).get("motion") or "evidence"),
        "manualMediaFit": str((scene.get("_book_manual_media") or {}).get("fit") or "contain"),
        "revealTimestamps": [
            round(float(value), 3)
            for value in (reveal_seconds or [])
            if isinstance(value, (int, float)) and 0 <= float(value) <= float(duration)
        ],
    }


def _select_source_media(scene_data, broll_path=None):
    """Return the asset selected by the pipeline's visual-priority policy."""
    has_selected_asset = "_visual_asset_path" in scene_data
    selected_asset = scene_data.get("_visual_asset_path") if has_selected_asset else None
    selected_source = str(scene_data.get("_visual_asset_source") or "")
    if _is_data_slide_scene(scene_data) and selected_source != "book_manual":
        # J-R3：數據幕是全幅投影片，背後不得放 B-roll reel 或任何通用
        # 影片／素材；只保留圖表圖片（chart）與 NotebookLM 頁面
        # （notebooklm）作為內容本身，其餘一律回傳無媒體＋native。
        if selected_source == "notebooklm_studio":
            notebooklm_path = scene_data.get("notebooklm_slide_path")
            if notebooklm_path and selected_asset == notebooklm_path:
                return notebooklm_path, "notebooklm"
            return None, "native"
        chart_points = _chart_payload(scene_data.get("chart")).get("points") or []
        animated_native_chart = (
            not broll_path
            and len(chart_points) >= 2
            and "bar" in _layout(scene_data)
            and selected_source == "native"
        )
        # 可動畫的原生圖表（≥2 點長條圖）由 chart 資料現場畫，不用靜態圖；
        # J-R3 不得蓋掉這條既有規則（否則靜態圖會取代動畫圖表）。
        if animated_native_chart:
            return None, "native"
        chart_path = scene_data.get("chart_path")
        if chart_path:
            chart = scene_data.get("chart") if isinstance(scene_data.get("chart"), dict) else {}
            # K-R1：原生程式圖表頁一定回到 chart 角色。resolve_native_chart
            # 只設 chart／chart_path／visual_type，從不設 _visual_asset_path，
            # 且 resolve_story_visual_asset 對這類頁回傳 path=None——舊條件
            # `selected_asset == chart_path` 永遠不成立，角色一定翻成
            # native，進而觸發 metrics_requires_data_cards 炸掉整個 build
            #（run 48941928781）。圖表圖片本身就是該幕的數據內容。
            is_native_chart = (
                str(chart.get("source") or "") == "native_chart"
                or str(scene_data.get("visual_type") or "").lower() in ("native", "chart")
            )
            if is_native_chart and os.path.isfile(str(chart_path)):
                return chart_path, "chart"
        return None, "native"
    chart_points = _chart_payload(scene_data.get("chart")).get("points") or []
    animated_native_chart = (
        not broll_path
        and len(chart_points) >= 2
        and "bar" in _layout(scene_data)
        and selected_source == "native"
    )
    source_media = (
        selected_asset if selected_source == "book_manual" else
        broll_path
        or (None if animated_native_chart else selected_asset)
        or (scene_data.get("chart_path") if has_selected_asset and selected_source == "native" and not animated_native_chart else None)
        or (
            None if has_selected_asset
            else scene_data.get("chart_path") or scene_data.get("notebooklm_slide_path")
        )
    )
    media_role = (
        "book_manual" if source_media and selected_source == "book_manual" else
        "broll" if broll_path else
        "notebooklm" if source_media and selected_source == "notebooklm_studio" else
        "chart" if source_media and scene_data.get("chart_path") and source_media == scene_data.get("chart_path") else
        "notebooklm" if (
            source_media and not has_selected_asset
            and scene_data.get("notebooklm_slide_path")
            and source_media == scene_data.get("notebooklm_slide_path")
        ) else
        "native"
    )
    return source_media, media_role


def _media_type(path):
    if not path:
        return None
    suffix = Path(path).suffix.lower()
    if suffix in {".mp4", ".mov", ".m4v", ".webm", ".mkv"}:
        return "video"
    if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        return "image"
    return None


def _copy_media(
    engine_dir, source, *, source_start_seconds=0.0, source_end_seconds=None,
    panel=False, fit="contain", panel_size=(720, 600),
):
    """Stage media for Revideo; manual clips are trimmed, framed and always silent."""
    if not source or not os.path.isfile(source):
        return None
    kind = _media_type(source)
    if kind is None:
        return None
    source = Path(source)
    source_start = max(0.0, float(source_start_seconds or 0.0))
    source_end = float(source_end_seconds) if source_end_seconds is not None else None
    fit = str(fit or "contain").lower()
    panel_width, panel_height = (int(panel_size[0]), int(panel_size[1])) if panel else (720, 600)
    panel_width = max(1, min(1920, panel_width))
    panel_height = max(1, min(1080, panel_height))
    digest_builder = hashlib.sha256()
    with source.open("rb") as source_handle:
        for chunk in iter(lambda: source_handle.read(1024 * 1024), b""):
            digest_builder.update(chunk)
    digest_builder.update(
        json.dumps({
            "start": round(source_start, 3),
            "end": round(source_end, 3) if source_end is not None else None,
            "panel": bool(panel),
            "panel_size": [panel_width, panel_height],
            "fit": fit,
            "pad": "0x080d16" if panel else None,
        }, sort_keys=True).encode("utf-8")
    )
    digest = digest_builder.hexdigest()[:16]
    target_dir = engine_dir / "public" / "production-assets"
    target_dir.mkdir(parents=True, exist_ok=True)

    if kind == "video":
        # Normalize to silent H.264 MP4. Trim the original source before encoding;
        # Revideo then loops only the selected source interval during its display window.
        target = target_dir / (digest + ".h264-v2.mp4")
        if not target.is_file() or target.stat().st_size < 1024:
            normalized = target_dir / (digest + ".h264-v2.normalized.mp4")
            if panel:
                if fit == "cover":
                    video_filter = f"scale={panel_width}:{panel_height}:force_original_aspect_ratio=increase,crop={panel_width}:{panel_height}"
                else:
                    video_filter = f"scale={panel_width}:{panel_height}:force_original_aspect_ratio=decrease,pad={panel_width}:{panel_height}:(ow-iw)/2:(oh-ih)/2:color=0x080d16"
            else:
                video_filter = "scale=w='min(1920,iw)':h='min(1080,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"
            command = ["ffmpeg", "-y"]
            if source_start > 0:
                command.extend(["-ss", f"{source_start:.3f}"])
            command.extend(["-i", str(source)])
            if source_end is not None:
                if source_end <= source_start:
                    raise ValueError("手動影片來源結束秒數必須大於來源起始秒數")
                command.extend(["-t", f"{source_end - source_start:.3f}"])
            command.extend([
                "-map", "0:v:0", "-vf", video_filter,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart",
                str(normalized),
            ])
            try:
                subprocess.run(command, check=True, capture_output=True, timeout=180)
                if not normalized.is_file() or normalized.stat().st_size < 1024:
                    raise RuntimeError("FFmpeg did not produce a usable normalized MP4 clip.")
                normalized.replace(target)
            finally:
                normalized.unlink(missing_ok=True)
        return "/production-assets/" + target.name

    if panel:
        target = target_dir / (digest + ".panel.jpg")
        if not target.is_file() or target.stat().st_size < 1024:
            if fit == "cover":
                image_filter = f"scale={panel_width}:{panel_height}:force_original_aspect_ratio=increase,crop={panel_width}:{panel_height}"
            else:
                image_filter = f"scale={panel_width}:{panel_height}:force_original_aspect_ratio=decrease,pad={panel_width}:{panel_height}:(ow-iw)/2:(oh-ih)/2:color=0x080d16"
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(source), "-vf", image_filter,
                 "-frames:v", "1", "-q:v", "2", str(target)],
                check=True, capture_output=True, timeout=60,
            )
        return "/production-assets/" + target.name

    target = target_dir / (digest + source.suffix.lower())
    if not target.exists():
        shutil.copy2(source, target)
    return "/production-assets/" + target.name

@lru_cache(maxsize=1)
def _chromium_path():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            return playwright.chromium.executable_path
    except Exception:
        return os.getenv("CHROMIUM_EXECUTABLE_PATH", "")


def _ensure_node_modules(repo_root):
    link = repo_root / "node_modules"
    if link.exists():
        return
    root = subprocess.run(
        ["npm", "root", "-g"], check=True, capture_output=True, text=True, timeout=15
    ).stdout.strip()
    if not root or not Path(root).is_dir():
        raise RuntimeError("Revideo global Node.js packages are not installed.")
    link.symlink_to(root, target_is_directory=True)


def _frame_normalization_filter(expected_frames, fps=30):
    """Build a deterministic CFR filter that trims/pads only within the validated tolerance."""
    expected_frames = max(1, int(expected_frames))
    fps = max(1, int(fps))
    return (
        f"fps={fps},tpad=stop_mode=clone:stop_duration=1,"
        f"trim=end_frame={expected_frames},setpts=N/({fps}*TB),format=yuv420p"
    )


def _manual_asset_schedule(manual_assets, duration):
    """Normalize per-scene manual asset windows and reject visual collisions."""
    rows = []
    total = max(0.5, float(duration))
    for item in manual_assets or []:
        if not isinstance(item, dict):
            continue
        start = item.get("start_seconds")
        if start is None:
            start = float(item.get("start_fraction") or 0) * total
        start = max(0.0, min(float(start), max(0.0, total - 0.5)))
        length = max(0.5, min(float(item.get("duration_seconds") or 8), total - start))
        rows.append({"asset": dict(item), "start": start, "end": start + length, "duration": length})
    rows.sort(key=lambda row: (row["start"], str(row["asset"].get("id") or "")))
    positions = {str(row["asset"].get("position") or "right") for row in rows}
    if len(positions) > 1:
        raise ValueError("同一幕的多筆人工素材必須使用相同畫面版型；請統一設定位置")
    for previous, current in zip(rows, rows[1:]):
        if current["start"] < previous["end"] - 0.05:
            raise ValueError(
                "同一幕的人工素材顯示時間重疊："
                + str(previous["asset"].get("id") or "unknown")
                + " / " + str(current["asset"].get("id") or "unknown")
                + "；請調整旁白錨點或顯示秒數，避免畫面互相覆蓋"
            )
    return rows


def _manual_timeline_segments(schedule_paths, duration):
    """把人工素材排程展開成連續片段：素材片段之間的空檔標為 gap。

    回傳 [(種類, 路徑, 秒數, 在本幕時間軸上的起點)]。
    """
    segments = []
    cursor = 0.0
    for row, staged_path in schedule_paths:
        if row["start"] > cursor + 0.01:
            segments.append(("gap", None, row["start"] - cursor, cursor))
        segments.append(("media", staged_path, row["duration"], row["start"]))
        cursor = row["end"]
    total = max(0.5, float(duration))
    if cursor < total - 0.01:
        segments.append(("gap", None, total - cursor, cursor))
    return segments


def _manual_timeline_command(segments, panel_size, output, total, *, gap_fill_path=None):
    """建立人工素材時間軸的 FFmpeg 指令。

    - 每個片段都輸出成素材框的實際像素尺寸，Revideo 不再二次縮放而產生黑邊；
    - gap_fill_path 存在時，素材之間的空檔改播同一幕的 B-roll（依時間軸位置取段），
      素材框不再長時間空白；沒有 B-roll 時維持深色底。
    - 片段交界以短淡入／淡出銜接，避免硬切。
    """
    width, height = int(panel_size[0]), int(panel_size[1])
    gap_kind = _media_type(gap_fill_path) if gap_fill_path else None
    command = ["ffmpeg", "-y"]
    filters = []
    labels = []
    cover = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
    contain = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x080d16"
    )
    for index, (kind, path, seconds, start) in enumerate(segments):
        if kind == "gap" and gap_kind == "video":
            command.extend([
                "-stream_loop", "-1", "-ss", f"{max(0.0, start):.3f}",
                "-t", f"{seconds:.3f}", "-i", str(gap_fill_path),
            ])
            chain = cover
        elif kind == "gap" and gap_kind == "image":
            command.extend([
                "-loop", "1", "-framerate", "30", "-t", f"{seconds:.3f}",
                "-i", str(gap_fill_path),
            ])
            chain = cover
        elif kind == "gap":
            command.extend([
                "-f", "lavfi", "-t", f"{seconds:.3f}",
                "-i", f"color=c=0x080d16:s={width}x{height}:r=30",
            ])
            chain = contain
        elif _media_type(str(path)) == "image":
            command.extend([
                "-loop", "1", "-framerate", "30", "-t", f"{seconds:.3f}",
                "-i", str(path),
            ])
            chain = contain
        else:
            command.extend(["-stream_loop", "-1", "-i", str(path)])
            chain = contain
        chain += (
            f",setsar=1,fps=30,tpad=stop_mode=clone:stop_duration={seconds:.3f},"
            f"trim=duration={seconds:.3f},setpts=PTS-STARTPTS"
        )
        fade = min(0.3, seconds / 3.0)
        if fade >= 0.1 and (kind == "media" or gap_kind):
            chain += f",fade=t=in:st=0:d={fade:.3f}:c=0x080d16"
            if index < len(segments) - 1:
                chain += f",fade=t=out:st={max(0.0, seconds - fade):.3f}:d={fade:.3f}:c=0x080d16"
        label = f"manual{index}"
        filters.append(f"[{index}:v]{chain}[{label}]")
        labels.append(f"[{label}]")
    filters.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0[outv]")
    command.extend([
        "-filter_complex", ";".join(filters), "-map", "[outv]", "-an",
        "-t", f"{float(total):.3f}", "-r", "30", "-c:v", "libx264",
        "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(output),
    ])
    return command


def _resolve_manual_source(engine_dir, source):
    """解析人工素材路徑：相對路徑先對 repo 根目錄解析。

    舊程式用 os.path.isfile(source) 直接判斷，相對路徑的成敗取決於當時
    CWD 是否為 repo 根目錄；在 Actions 以外的位置執行時會誤判遺失。
    """
    source = str(source or "").strip()
    if not source:
        return source
    if os.path.isabs(source) or os.path.isfile(source):
        return source
    repo_root = Path(engine_dir).resolve().parent
    candidate = repo_root / source
    if candidate.is_file():
        return str(candidate)
    return source


def _is_auto_curated_manual_asset(item):
    """判斷人工素材是否為自動策展產生（檔案中途遺失時可跳過不擋片）。

    apply 階段會帶 auto_curated 旗標；舊資料或未經 apply 的排程則以
    Mini Story 舊版策展器的 mini_auto_ 機械命名判斷。人工指定的素材
    兩者皆無，檔案遺失仍維持硬失敗。
    """
    if isinstance(item, dict) and item.get("auto_curated") is True:
        return True
    if str((item or {}).get("asset_origin") or "") == "ai_auto":
        return True
    return str((item or {}).get("id") or "").startswith("mini_auto_")


def _compose_manual_visual_timeline(engine_dir, schedule, duration, *, panel_size=(720, 600), gap_fill_path=None):
    """把同一幕的人工圖片／影片合成一支靜音時間軸影片。

    回傳 {"path": 影片路徑, "gap_fill": 空檔是否已用 B-roll 補滿}；沒有素材時回傳 None。
    排程裡的自動策展素材若在製片中途遺失（例如素材庫容量管理清掉剛
    驗證過的檔案，run 48898128167 的 mini_auto_c6_p4），跳過該筆、改用
    B-roll 補空檔，不讓整支片硬失敗；全部遺失時回傳 None，由呼叫端改
    走 B-roll。人工指定素材檔案遺失仍是設定錯誤，維持硬失敗。
    """
    if not schedule:
        return None
    panel_size = (max(2, int(panel_size[0]) // 2 * 2), max(2, int(panel_size[1]) // 2 * 2))
    target_dir = engine_dir / "public" / "production-assets"
    target_dir.mkdir(parents=True, exist_ok=True)
    staged = []
    for row in schedule:
        item = row["asset"]
        source = _resolve_manual_source(engine_dir, str(item.get("path") or "").strip())
        if not source or not os.path.isfile(source):
            if _is_auto_curated_manual_asset(item):
                print(
                    "[REVIDEO_MANUAL_TIMELINE] 跳過遺失的自動素材 "
                    + str(item.get("id") or source)
                    + "：檔案在製片中途已不存在（素材庫容量管理或快取輪替），改用 B-roll"
                )
                continue
            raise RuntimeError("人工指定素材不存在：" + (str(item.get("id") or source) or "(empty path)"))
        # 依每筆素材自己的 fit 設定（contain／cover）直接輸出成素材框尺寸。
        staged_path = _copy_media(
            engine_dir, source,
            source_start_seconds=item.get("source_start_seconds", 0),
            source_end_seconds=item.get("source_end_seconds"),
            panel=True, fit=item.get("fit", "contain"), panel_size=panel_size,
        )
        if not staged_path:
            raise RuntimeError("人工指定素材格式不支援：" + str(item.get("id") or source))
        staged.append((row, engine_dir / "public" / staged_path.lstrip("/")))

    if not staged:
        return None
    segments = _manual_timeline_segments(staged, duration)
    if not segments:
        return None
    total = max(0.5, float(duration))
    if gap_fill_path and not (os.path.isfile(gap_fill_path) and _media_type(gap_fill_path)):
        gap_fill_path = None
    has_gap = any(kind == "gap" for kind, _, _, _ in segments)
    attempts = [gap_fill_path, None] if gap_fill_path and has_gap else [None]
    last_error = None
    for fill in attempts:
        digest = hashlib.sha256(json.dumps({
            "assets": [
                {"id": row["asset"].get("id"), "start": round(row["start"], 3),
                 "duration": round(row["duration"], 3), "path": str(path)}
                for row, path in staged
            ],
            "panel_size": list(panel_size), "duration": round(total, 3),
            "gap_fill": os.path.abspath(fill) if fill else None, "contract": "manual-timeline-v2",
        }, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:18]
        output = target_dir / (digest + ".manual-timeline.mp4")
        command = _manual_timeline_command(segments, panel_size, output, total, gap_fill_path=fill)
        try:
            subprocess.run(command, check=True, capture_output=True, timeout=max(120, int(total * 4)))
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            # B-roll 補空檔失敗時不讓整幕失敗：退回深色底的人工素材時間軸。
            last_error = error
            output.unlink(missing_ok=True)
            if fill:
                print("[REVIDEO_MANUAL_TIMELINE] B-roll 補空檔失敗，改用深色底：" + str(error)[:300])
                continue
            raise
        if not output.is_file() or output.stat().st_size < 1024:
            raise RuntimeError("FFmpeg 未產生有效的多素材時間軸影片")
        return {"path": str(output), "gap_fill": bool(fill)}
    raise RuntimeError("FFmpeg 未產生有效的多素材時間軸影片：" + str(last_error))


# K-R2：只有這類「單幕內容缺口」可降級為警告，絕不因此中止整個 build。
# O-R1：evidence_requires_supporting_content 同理——一張只有標題＋引言、
# 沒有 supporting／body 的 evidence 頁，卡片本身仍能正常渲染（引言卡＋
# 「依來源資料交叉核對」備援標籤），不值得炸掉整個 build（N 輪 slide 51
# 就是這樣炸掉 28 分鐘渲染的）。真正的修復在切分帶內容（O-R3）與
# evidence 空頁降級為 quote（O-R1(b)，build_minimal_story.py），這裡是
# 共用渲染器的最後一道防線，保護三條產線。
_DOWNGRADED_EMPTY_CONTENT = (
    "metrics_requires_data_cards",
    "evidence_requires_supporting_content",
)


def _slide_layout_hard_failures(text_layout):
    """Split telemetry failures into hard failures and downgradable warnings.

    Returns (is_hard, hard_failures, downgraded). A slide whose ONLY problem
    is metrics_requires_data_cards (a formula/chart page with no declared
    data cards) or evidence_requires_supporting_content (an evidence page
    with no supporting/body content — its cards still render with the
    quote plus the fallback support label) is a warning, not a reason to
    kill the whole render.
    Q-R1: truncated_text_count > 0 is a hard failure — the renderer-side
    glyph-width model (slide_text_fit) found text that cannot be shown in
    full at >=42px; the preflight must split the page first, never ship
    a sentence cut off with "...".
    """
    text_layout = text_layout if isinstance(text_layout, dict) else {}
    empty_required = list(text_layout.get("empty_required_content") or [])
    downgraded = [item for item in empty_required if item in _DOWNGRADED_EMPTY_CONTENT]
    other_empty = [item for item in empty_required if item not in _DOWNGRADED_EMPTY_CONTENT]
    hard = {
        "empty_required_content": other_empty,
        "overlap_count": text_layout.get("overlap_count", 0),
        "overflow_findings": text_layout.get("overflow_findings") or [],
        "small_text_count": text_layout.get("small_text_count", 0),
        "low_contrast_count": text_layout.get("low_contrast_count", 0),
        "unknown_contrast_count": text_layout.get("unknown_contrast_count", 0),
        "truncated_text_count": int(text_layout.get("truncated_text_count") or 0),
        "truncation_details": text_layout.get("truncation_details") or [],
    }
    is_hard = bool(
        other_empty
        or hard["overlap_count"]
        or hard["overflow_findings"]
        or hard["small_text_count"]
        or hard["low_contrast_count"]
        or hard["unknown_contrast_count"]
        or hard["truncated_text_count"]
    )
    return is_hard, hard, downgraded


def _preflight_one_slide_layout(page, duration, reveal, index, charts_dir):
    """Shared per-slide geometry check (K-R3/O-R2): build the exact
    render-time payload for one slide and run slide-layout telemetry on it.

    Returns a dict with slide/title/layout/media_role/text_layout plus
    is_hard/hard_failures/downgraded — or an "error" entry when the
    payload itself cannot be built. Never raises for a slide's own
    problem, so callers can report every failing slide at once.
    """
    import copy

    from media.slide_layout_telemetry import build_revideo_text_layout

    scene_data = copy.deepcopy(page)
    try:
        if scene_data.get("chart_spec") and not scene_data.get("chart_path"):
            from media.native_charts import resolve_native_chart

            resolve_native_chart(scene_data, charts_dir)
        # Mirror render_main_story's normalize step (layout/visual_elements).
        from media.storyboard import normalize_scene

        normalized = normalize_scene(
            {
                **scene_data,
                "visual_query": scene_data.get("visual_query") or scene_data.get("broll_query") or "",
                "visual_type": scene_data.get("visual_type") or (
                    "chart" if scene_data.get("chart") else "broll"
                ),
            },
            index + 1,
            fallback_query=scene_data.get("visual_query") or scene_data.get("broll_query") or "",
        )
        scene_data.update(normalized)
        # Mirror the render loop's asset decision with B-roll off. Manual
        # pages are overridden to book_manual at render time.
        if scene_data.get("manual_visual_assets"):
            scene_data["_visual_asset_path"] = "manual_visual_timeline"
            scene_data["_visual_asset_source"] = "book_manual"
        else:
            from media.story_slides import resolve_story_visual_asset

            visual_asset_info = resolve_story_visual_asset(scene_data, None)
            scene_data["_visual_asset_path"] = visual_asset_info.get("path")
            scene_data["_visual_asset_source"] = visual_asset_info.get("source")
        _source_media, media_role = _select_source_media(scene_data, None)
        payload = _scene_payload(scene_data, duration, None, reveal, media_role)
        # M-R3：溫度計圖例是燒進圖表 PNG 的文字，設計稽核看不到它；
        # 把量到的圖例 bbox 當 extra element 傳進去，底帶檢查才能抓到
        #（L 輪就是這樣盲目通過，才讓圖例第 2 行半切、第 3 行全遮
        # 的結尾頁一路放行）。
        extra_elements = []
        chart_spec = scene_data.get("chart_spec") or {}
        if isinstance(chart_spec, dict) and chart_spec.get("kind") == "thermometer_gauge":
            from media.native_charts import thermometer_legend_bbox

            left, top, right, bottom = thermometer_legend_bbox()
            extra_elements.append({
                "role": "chart_legend",
                "text": "溫度計圖例（冷區／常態區／熱區）",
                "font_size": 40,
                "bounds_px": {"left": left, "top": top, "right": right, "bottom": bottom},
            })
        text_layout = build_revideo_text_layout(payload, index + 1, extra_elements=extra_elements)
    except Exception as error:  # noqa: BLE001 - preflight reports, never crashes
        return {
            "slide": index + 1,
            "title": str(page.get("big") or page.get("title") or ""),
            "layout": _layout(page),
            "error": "{}: {}".format(type(error).__name__, error),
        }
    is_hard, hard_failures, downgraded = _slide_layout_hard_failures(text_layout)
    return {
        "slide": index + 1,
        "title": str(page.get("big") or page.get("title") or ""),
        "layout": text_layout.get("layout"),
        "media_role": media_role,
        "text_layout": text_layout,
        "is_hard": is_hard,
        "hard_failures": hard_failures,
        "downgraded": downgraded,
    }


def _preflight_page_items(pages, default_duration):
    """Normalize preflight input into (page, duration, reveal) triples.

    ``pages`` accepts raw page dicts or page_data items
    (``{"page": ..., "dur": ..., "reveal": ...}``).
    """
    items = []
    for entry in (pages or []):
        if isinstance(entry, dict) and isinstance(entry.get("page"), dict):
            items.append((
                entry["page"],
                float(entry.get("dur") or default_duration),
                entry.get("reveal"),
            ))
        elif isinstance(entry, dict):
            items.append((entry, float(default_duration), None))
    return items


def preflight_data_slide_layouts(pages, *, native_charts_dir=None, default_duration=30.0):
    """K-R3: fail-fast geometry gate for data slides, before TTS/rendering.

    Simulates the exact render-time media-role decision for every data slide
    and runs slide-layout telemetry on the resulting payload. Data slides
    never take B-roll (``_effective_broll_path`` forces it off), so their
    media role is deterministic before any Pixabay/TTS work — a regression
    like J-R3 (native chart role flipping to native, run 48941928781) is
    caught here in seconds instead of exploding at slide N minutes later.
    Non-data slides are skipped: their media role depends on B-roll that is
    not resolved yet, and their geometry is still guarded per-slide inside
    ``render_revideo_slide``.

    ``pages`` accepts raw page dicts or page_data items
    (``{"page": ..., "dur": ..., "reveal": ...}``). Returns a list of
    hard-failure dicts (empty list = pass); never raises for a slide's own
    geometry problem, so callers can report every failing slide at once.
    """
    charts_dir = native_charts_dir or os.path.join(os.getcwd(), "native_charts")
    failures = []
    for index, (page, duration, reveal) in enumerate(
        _preflight_page_items(pages, default_duration)
    ):
        if not _is_data_slide_scene(page):
            continue
        result = _preflight_one_slide_layout(page, duration, reveal, index, charts_dir)
        if "error" in result:
            failures.append({key: result[key] for key in ("slide", "title", "layout", "error")})
        elif result["is_hard"]:
            failures.append({
                "slide": result["slide"],
                "title": result["title"],
                "layout": result["layout"],
                "media_role": result["media_role"],
                "hard_failures": result["hard_failures"],
            })
    return failures


def preflight_all_slide_layouts(pages, *, native_charts_dir=None, default_duration=30.0):
    """O-R2: fail-fast geometry gate for EVERY slide on the final beat list.

    K-R3's preflight_data_slide_layouts only checks data slides (their
    media role is deterministic pre-B-roll); non-data slides were skipped
    on the grounds that their role depends on unresolved B-roll — which
    is how N round's bare evidence fragment (slide 51, layout evidence,
    no supporting/body) sailed through preflight and killed the render
    28 minutes in. The geometry telemetry depends on layout + scene
    content, not on which B-roll (if any) the slide eventually takes,
    so the same render-time payload construction is a faithful check for
    every slide. Call on the final beat list (after split/vary/pin/
    normalize/auto-break): a slide that would hard-fail at render is
    listed here in seconds, before B-roll search and rendering.
    (The final list only exists after TTS-measured splitting, so this
    gate sits post-TTS but pre-render — it saves the 28-minute render,
    not the 3–4 minute TTS; see the second preflight call site.)

    Returns a list of hard-failure dicts (empty list = pass); never raises
    for a slide's own geometry problem, so callers can report every
    failing slide at once.
    """
    charts_dir = native_charts_dir or os.path.join(os.getcwd(), "native_charts")
    failures = []
    for index, (page, duration, reveal) in enumerate(
        _preflight_page_items(pages, default_duration)
    ):
        result = _preflight_one_slide_layout(page, duration, reveal, index, charts_dir)
        if "error" in result:
            failures.append({key: result[key] for key in ("slide", "title", "layout", "error")})
        elif result["is_hard"]:
            failures.append({
                "slide": result["slide"],
                "title": result["title"],
                "layout": result["layout"],
                "media_role": result["media_role"],
                "hard_failures": result["hard_failures"],
            })
    return failures


def render_revideo_slide(slide, duration, broll_path, output_path, slide_index, *, reveal_seconds=None, frame_count=None, audit_path=None):
    """Render one complete visual scene; narration/audio/subtitles remain in the existing pipeline."""
    started = time.monotonic()
    repo_root = Path(__file__).resolve().parents[1]
    engine_dir = repo_root / "revideo_engine"
    render_script = engine_dir / "render.mjs"
    if not render_script.is_file():
        raise FileNotFoundError("Revideo engine source is missing: " + str(render_script))
    _ensure_node_modules(repo_root)

    scene_data = dict(slide) if isinstance(slide, dict) else {}
    # H2：原生重製路徑（preflight 否決後）不會再跑 build 迴圈的
    # resolve_native_chart；chart_spec 若還沒解析成 PNG，在此惰性解析，
    # 否則重製幕拿不到圖表、只剩格線底。主路徑已解析過的會命中快取檔。
    if scene_data.get("chart_spec") and not scene_data.get("chart_path"):
        from media.native_charts import resolve_native_chart

        resolve_native_chart(
            scene_data,
            os.path.join(
                os.path.dirname(os.path.abspath(str(output_path))),
                "native_charts",
            ),
        )
    manual_assets = scene_data.get("manual_visual_assets")
    manual_assets = scene_data.get("manual_visual_assets")
    if not isinstance(manual_assets, list) or not manual_assets:
        manual_assets = scene_data.get("book_manual_images")
    if not isinstance(manual_assets, list) or not manual_assets:
        legacy_manual = scene_data.get("book_manual_image")
        manual_assets = [legacy_manual] if isinstance(legacy_manual, dict) else []
    manual_assets = [dict(item) for item in manual_assets if isinstance(item, dict)]
    manual_media = None
    manual_gap_fill = None
    if manual_assets:
        from media.slide_overlay_plan import manual_media_size
        schedule = _manual_asset_schedule(manual_assets, duration)
        manual_layout = str(schedule[0]["asset"].get("position") or "right")
        # 不論一筆或多筆，一律合成為整幕長度的時間軸影片：尺寸等於畫面上的素材框，
        # 素材之間的空檔以本幕 B-roll 補滿，素材框不會長時間空白。
        manual_gap_fill = (
            broll_path if broll_path and os.path.isfile(broll_path) and _media_type(broll_path) else None
        )
        composite = _compose_manual_visual_timeline(
            engine_dir, schedule, duration,
            panel_size=manual_media_size(manual_layout), gap_fill_path=manual_gap_fill,
        )
        if not composite:
            # 排程裡的自動策展素材全數在製片中途遺失（run 48898128167）：
            # 不擋整支片，清除本幕已綁定的人工素材選擇，改走 B-roll。
            print(
                "[REVIDEO_MANUAL_TIMELINE] 本幕人工素材皆已失效，改用 B-roll 背景："
                + ", ".join(str(row["asset"].get("id") or "") for row in schedule)
            )
            scene_data.pop("_visual_asset_path", None)
            scene_data.pop("_visual_asset_source", None)
            scene_data.pop("_book_manual_media", None)
        else:
            if not composite.get("gap_fill"):
                manual_gap_fill = None
            manual_media = {
                "id": "manual_visual_timeline",
                "path": composite["path"],
                "media_type": "video",
                "start_seconds": 0,
                "duration_seconds": float(duration),
                "position": manual_layout,
                "motion": schedule[0]["asset"].get("motion") or "evidence",
                "fit": "cover",
                "source_start_seconds": 0,
                "source_end_seconds": None,
                "gap_fill": bool(manual_gap_fill),
                "windows": [
                    {"start": row["start"], "end": row["end"],
                     "motion": row["asset"].get("motion") or "evidence",
                     "id": row["asset"].get("id")}
                    for row in schedule
                ],
            }
            manual_path = str(manual_media.get("path") or "").strip()
            if not manual_path or not os.path.isfile(manual_path):
                raise RuntimeError("人工圖片／影片素材不存在：" + (manual_path or "(empty path)"))
            scene_data["_visual_asset_path"] = manual_path
            scene_data["_visual_asset_source"] = "book_manual"
            scene_data["_book_manual_media"] = manual_media
    # H7（Mo 2026-12-12）：數據幕不配 B-roll——投影片本身就是全幅畫面，
    # 背後不放一支影片在跑。book_manual（Book 人工素材）不受影響，
    # _select_source_media 仍優先取人工素材時間軸。
    broll_path = _effective_broll_path(scene_data, broll_path)
    source_media, media_role = _select_source_media(scene_data, broll_path)
    if media_role == "book_manual" and manual_media and source_media == manual_media.get("path"):
        # 合成後的時間軸已位於 Revideo public 目錄且尺寸正確，不需再次轉檔。
        media_url = "/production-assets/" + Path(source_media).name
    elif media_role == "book_manual":
        from media.slide_overlay_plan import manual_media_size
        media_url = _copy_media(
            engine_dir,
            source_media,
            panel=True,
            fit=str((scene_data.get("_book_manual_media") or {}).get("fit") or "contain"),
            panel_size=manual_media_size((scene_data.get("_book_manual_media") or {}).get("position")),
        )
    else:
        media_url = _copy_media(engine_dir, source_media)
    if source_media and not media_url:
        raise RuntimeError("Revideo received a missing or unsupported visual asset: " + str(source_media))
    fps = 30
    target_duration = (
        max(1, int(frame_count)) / float(fps)
        if frame_count is not None else max(1.0 / fps, float(duration))
    )
    output_path = str(Path(output_path).resolve())
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    scene_payload = _scene_payload(scene_data, target_duration, media_url, reveal_seconds, media_role)
    payload = {
        "scene": scene_payload, "duration": target_duration,
        "output": output_path, "chromium": _chromium_path(),
    }
    from media.production_telemetry import record_stage
    record_stage("broll_timeline_allocation", target_duration,
        slide=int(slide_index) + 1, requested_asset=os.path.basename(broll_path) if broll_path else None,
        selected_source=media_role,
        allocated_seconds=round(target_duration if media_role == "broll" else 0.0, 3))
    engine_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", suffix=".json",
        prefix="scene-", dir=str(engine_dir), delete=False,
    ) as handle:
        payload_path = Path(handle.name)
        json.dump(payload, handle, ensure_ascii=False)
    try:
        timeout = max(90, int(os.getenv("REVIDEO_SCENE_TIMEOUT_SECONDS", "240")))
        env = os.environ.copy()
        env.setdefault("DISABLE_TELEMETRY", "true")
        env["NODE_PATH"] = str(Path(subprocess.run(
            ["npm", "root", "-g"], check=True, capture_output=True, text=True
        ).stdout.strip()))
        global LAST_NODE_ERROR_TAIL
        LAST_NODE_ERROR_TAIL = ""
        try:
            subprocess.run(
                ["node", str(render_script), str(payload_path)],
                cwd=str(engine_dir), env=env, check=True, timeout=timeout,
                capture_output=True, text=True,
            )
        except subprocess.CalledProcessError as node_error:
            # H1：node stderr（Revideo 內的 throw 訊息）以前直接丟失。
            # 留最後 30 行進例外與模組變數，preflight 紀錄才找得到根因。
            tail_source = (node_error.stderr or "") or (node_error.stdout or "")
            tail_lines = [line for line in tail_source.splitlines() if line.strip()]
            LAST_NODE_ERROR_TAIL = "\n".join(tail_lines[-30:])
            raise RuntimeError(
                "Revideo node render failed (exit {}): {}".format(
                    node_error.returncode,
                    LAST_NODE_ERROR_TAIL[-2000:] or "no node output captured",
                )
            ) from node_error
    finally:
        payload_path.unlink(missing_ok=True)
        if media_url:
            # media_url is always a Vite public URL, not an OS absolute path.
            media_file = engine_dir / "public" / media_url.lstrip("/")
            media_file.unlink(missing_ok=True)

    if not os.path.isfile(output_path) or os.path.getsize(output_path) < 1024:
        raise RuntimeError("Revideo did not produce a usable slide MP4.")

    # renderVideo() always muxes a silent WAV when the scene has no audio.
    # Strip that track so the existing narration mixer is the only audio source.
    output_file = Path(output_path)
    if output_file.suffix.lower() == ".mp4":
        silent_output = output_file.with_name(output_file.stem + ".noaudio" + output_file.suffix)
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(output_file), "-an", "-c:v", "copy",
             "-movflags", "+faststart", str(silent_output)],
            check=True, capture_output=True, timeout=60,
        )
        silent_output.replace(output_file)

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
         "-show_entries", "stream=width,height,nb_read_frames,r_frame_rate,duration",
         "-of", "json", output_path],
        check=True, capture_output=True, text=True, timeout=30,
    )
    streams = json.loads(probe.stdout or "{}").get("streams") or []
    if not streams:
        raise RuntimeError("Revideo MP4 has no decodable video stream.")
    stream = streams[0]
    actual_frames = int(stream.get("nb_read_frames") or 0)
    expected_frames = max(1, int(frame_count)) if frame_count is not None else round(target_duration * fps)
    if int(stream.get("width") or 0) != 1920 or int(stream.get("height") or 0) != 1080:
        raise RuntimeError("Revideo output resolution must be 1920x1080.")
    if abs(actual_frames - expected_frames) > 3:
        raise RuntimeError(
            "Revideo frame-count mismatch: expected {}, got {}".format(
                expected_frames, actual_frames
            )
        )

    # Revideo's inclusive project range can emit one extra B-roll frame. Never
    # let that small discrepancy leak into the shared narration/subtitle timeline:
    # normalize every accepted scene to the exact requested CFR frame count.
    if actual_frames != expected_frames:
        normalized_output = output_file.with_name(output_file.stem + ".cfr" + output_file.suffix)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(output_file),
                "-vf", _frame_normalization_filter(expected_frames, fps),
                "-frames:v", str(expected_frames), "-an", "-r", str(fps),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                str(normalized_output),
            ],
            check=True, capture_output=True, timeout=120,
        )
        normalized_output.replace(output_file)
        normalized_probe = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
                "-show_entries", "stream=width,height,nb_read_frames,r_frame_rate,duration",
                "-of", "json", output_path,
            ],
            check=True, capture_output=True, text=True, timeout=30,
        )
        normalized_streams = json.loads(normalized_probe.stdout or "{}").get("streams") or []
        if not normalized_streams:
            raise RuntimeError("Normalized Revideo MP4 has no decodable video stream.")
        stream = normalized_streams[0]
        actual_frames = int(stream.get("nb_read_frames") or 0)
        if (
            int(stream.get("width") or 0) != 1920
            or int(stream.get("height") or 0) != 1080
            or actual_frames != expected_frames
        ):
            raise RuntimeError(
                "Revideo CFR normalization failed: expected 1920x1080 and {} frames, got {}x{} and {} frames.".format(
                    expected_frames, stream.get("width"), stream.get("height"), actual_frames
                )
            )

    layout = _layout(slide if isinstance(slide, dict) else {})
    title_text = _text(scene_data.get("title") or scene_data.get("big"), 90)
    from media.revideo_visual_audit import audit_revideo_pixels
    from media.slide_layout_telemetry import build_revideo_text_layout, append_layout_summary
    # M-R3：同 preflight——溫度計圖例 bbox 併入稽核，否則這幕的設計
    # 稽核對圖例盲目（L 輪結尾頁就是這樣通過的）。
    render_extra_elements = []
    render_chart_spec = scene_data.get("chart_spec") or {}
    if isinstance(render_chart_spec, dict) and render_chart_spec.get("kind") == "thermometer_gauge":
        from media.native_charts import thermometer_legend_bbox

        legend_left, legend_top, legend_right, legend_bottom = thermometer_legend_bbox()
        render_extra_elements.append({
            "role": "chart_legend",
            "text": "溫度計圖例（冷區／常態區／熱區）",
            "font_size": 40,
            "bounds_px": {"left": legend_left, "top": legend_top, "right": legend_right, "bottom": legend_bottom},
        })
    text_layout = build_revideo_text_layout(scene_payload, int(slide_index) + 1, extra_elements=render_extra_elements)
    pixel_audit = audit_revideo_pixels(
        output_path, actual_frames / float(fps), media_role=media_role,
    )
    # OCR is disabled; renderer-declared geometry is authoritative.
    record_stage("slide_text_layout", 0, slide=int(slide_index) + 1, renderer="revideo",
        element_count=text_layout["element_count"], elements=text_layout["elements"],
        low_contrast_count=text_layout["low_contrast_count"],
        unknown_contrast_count=text_layout["unknown_contrast_count"],
        text_overlap_count=text_layout["overlap_count"],
        text_overlap_pairs=text_layout["overlap_pairs"],
        empty_required_content=text_layout["empty_required_content"],
        overflow_findings=text_layout.get("overflow_findings", []))
    from media.slide_layout_telemetry import append_stage_layout_summary
    append_stage_layout_summary()
    is_hard_failure, hard_failures, downgraded_warnings = _slide_layout_hard_failures(text_layout)
    if downgraded_warnings and not is_hard_failure:
        # K-R2：單幕內容缺口只記警告、繼續渲染，絕不因此中止整個 build。
        print(
            "[REVIDEO_LAYOUT_GEOMETRY_WARNING] slide {} 僅有可降級內容缺口 {}，"
            "繼續渲染：".format(slide_index, downgraded_warnings)
            + json.dumps({"layout": layout, "media_role": media_role}, ensure_ascii=False)
        )
    if is_hard_failure:
        failure_audit = {
            "slide": int(slide_index), "passed": False, "renderer": "revideo",
            "renderer_version": REVIDEO_RENDERER_VERSION, "layout": layout,
            "title": title_text, "media_role": media_role,
            "pixel_audit": pixel_audit, "text_layout": text_layout,
        }
        print("[REVIDEO_LAYOUT_GEOMETRY_FAILURE] " + json.dumps(failure_audit, ensure_ascii=False))
        if audit_path:
            audit_directory = os.path.dirname(os.path.abspath(audit_path))
            os.makedirs(audit_directory, exist_ok=True)
            with open(audit_path, "a", encoding="utf-8") as audit_file:
                audit_file.write(json.dumps(failure_audit, ensure_ascii=False) + "\n")
            append_layout_summary(audit_path, text_layout)
        raise RuntimeError(
            "Revideo renderer geometry validation failed for slide {}: ".format(slide_index)
            + json.dumps(hard_failures, ensure_ascii=False)
        )
    overflow_details = [
        {"code": finding, "message": finding}
        for finding in (text_layout.get("overflow_findings") or [])
    ]
    overlay_plan = scene_payload.get("overlay") or {}
    title_font_size = int(overlay_plan.get("titleFontSize") or (
        36 if len(title_text) > 36 else 42 if len(title_text) > 28 else 48 if len(title_text) > 18 else 58
    ))
    audit = {
        "text_layout": text_layout,
        "slide": int(slide_index),
        "passed": True,
        "renderer": "revideo",
        "renderer_version": REVIDEO_RENDERER_VERSION,
        "audio_policy": "source_audio_stripped; final narration mixed by existing FFmpeg pipeline",
        "slide_metadata": {
            "effective_layout": layout, "renderer": "revideo", "title": title_text,
        },
        "typography": {
            "title_font_size": title_font_size,
            "text_engine": "revideo",
            "measurement": "renderer_declared_font_size_and_text_geometry",
            "ocr_enabled": False,
            "text_element_count": text_layout.get("element_count", 0),
            "minimum_body_font_size_px": min((item.get("font_size", 999) for item in text_layout.get("elements", []) if item.get("role") != "title"), default=None),
            "small_text_count": text_layout.get("small_text_count", 0),
            "minimum_title_font_size_px": title_font_size,
        },
        "occupancy": {
            "text_occupied_bbox_ratio": pixel_audit.get("text_occupied_bbox_ratio"),
            "text_bottom_ratio": pixel_audit.get("text_bottom_ratio"),
            "text_bbox": pixel_audit.get("text_bbox"),
            "edge_risk": pixel_audit.get("edge_risk", False),
            "subtitle_safe_zone_overlap": pixel_audit.get("subtitle_safe_zone_overlap", False),
            "content_bottom_ratio": pixel_audit.get("text_bottom_ratio"),
            "safe_bottom_ratio": 0.80,
            "measurement": "fixed_scene_contract_not_pixel_sampling",
        },
        "topic_alignment": {
            "topic_reference": title_text,
            "status": "review_topic_relevance",
            "method": "not_semantically_verified_by_renderer",
            "topic_terms_checked": 0,
            "matched_terms": [],
        },
        "audit_method": "revideo_renderer_geometry_only",
        "pixel_audit": pixel_audit,
        "overflowDetails": overflow_details,
        "quality_scope": "render_integrity_and_renderer_declared_text_geometry; OCR is disabled and not required",
        "media": {
            "source": media_role, "media_type": _media_type(source_media),
            "composition": scene_payload.get("mediaComposition"),
            "manual_gap_fill": os.path.basename(manual_gap_fill) if manual_gap_fill else None,
        },
        "text_overlay": {
            "mode": overlay_plan.get("mode"), "timing_source": overlay_plan.get("timingSource"),
            "page_count": overlay_plan.get("pageCount"),
            "text_block_count": len(overlay_plan.get("texts") or []),
            "truncated_text_count": overlay_plan.get("truncatedCount"),
        } if overlay_plan else None,
        "media_role": media_role,
        "resolution": "1920x1080",
        "duration_seconds": round(actual_frames / float(fps), 3),
        "frame_count": actual_frames,
    }
    if audit_path:
        with open(audit_path, "a", encoding="utf-8") as audit_file:
            audit_file.write(json.dumps(audit, ensure_ascii=False) + "\n")
        summary = append_layout_summary(audit_path, text_layout)
        if summary is not None:
            record_stage("slide_layout_cross_scene_summary", 0,
                slide_count=summary["slide_count"],
                text_element_count=summary["text_element_count"],
                low_contrast_count=summary["low_contrast_count"],
                unknown_contrast_count=summary["unknown_contrast_count"],
                empty_content_slide_count=summary["empty_content_slide_count"])
    record_stage("broll_scene_render_result", 0, slide=int(slide_index) + 1,
        requested_asset=os.path.basename(broll_path) if broll_path else None,
        rendered_source=media_role, rendered_asset=os.path.basename(source_media) if source_media else None,
        rendered_seconds=round(actual_frames / float(fps), 3) if media_role == "broll" else 0.0,
        manual_gap_fill_asset=os.path.basename(manual_gap_fill) if manual_gap_fill else None,
        output=os.path.basename(output_path))
    print("[STORY_SLIDE_LAYOUT_AUDIT] " + json.dumps(audit, ensure_ascii=False))
    from media.production_telemetry import record_stage
    elapsed = time.monotonic() - started
    record_stage(
        "revideo_scene_render", elapsed, slide=int(slide_index),
        layout=layout, frames=actual_frames, media= audit["media"]["source"],
    )
    print("[REVIDEO] " + json.dumps({
        "slide": slide_index, "layout": layout, "frames": actual_frames,
        "media": audit["media"]["source"],
        "elapsed_seconds": round(elapsed, 2),
        "output": str(output_path),
    }, ensure_ascii=False))
    return str(output_path)
