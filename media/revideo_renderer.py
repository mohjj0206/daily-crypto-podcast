"""Production adapter for Revideo's headless, scene-driven renderer."""
import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
from functools import lru_cache
from pathlib import Path

from media.card_text_budget import (
    TITLE_MAX_CHARS,
    CardTextBudgetError,
    SlideBudgetSkipped,
    _shorten_at_clause,
    repair_scene_payload,
    validate_scene_payload,
)


REVIDEO_RENDERER_VERSION = "revideo-0.11.0-scene-v3"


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
    # 內容決議的版型優先：main_renderer 已依每頁實際標題／內文（assign_daily_layout
    # ＋ alternate_daily_layout ＋ synthesize_visual_elements）算出版型，Visual
    # Director 的 direction["layout"] 只是計畫階段的提示（計畫常全寫 quote，
    # 會蓋掉內容版型，14 張全變 impact_quote——2026-12-13 重測）。只有在
    # scene 沒有內容版型（空或 "auto" 佔位符）時，才退回 Visual Director 的提示。
    direction = scene.get("visual_direction") or {}
    resolved = str(
        scene.get("layout") or scene.get("layout_type") or ""
    ).strip().lower()
    if resolved and resolved != "auto":
        return resolved
    return str(
        direction.get("layout") or scene.get("layout") or scene.get("layout_type")
        or scene.get("slide_type") or "evidence"
    ).strip().lower()


def _checked_title(scene):
    """原生標題列的預算上限是 48 字（episode.tsx clean 上限）：超過會被 TSX
    靜靜切掉，所以在 payload 階段就 raising CardTextBudgetError，絕不讓
    切掉的標題走到 render。"""
    raw = str(
        scene.get("title") or scene.get("big") or scene.get("chapter_title") or "本集重點"
    ).strip()
    collapsed = " ".join(raw.split())
    if len(collapsed) > TITLE_MAX_CHARS:
        raise CardTextBudgetError(
            "title", "title", collapsed, 0, 2, max_chars=TITLE_MAX_CHARS,
            message=(
                "投影片標題超出 42px 預算：title（{n} 字／{limit} 字上限；"
                "超過會被 render 靜靜切掉）：{text!r}"
            ).format(n=len(collapsed), limit=TITLE_MAX_CHARS, text=collapsed[:60]),
        )
    return collapsed


def _validate_or_repair_payload(scene_payload, slide_index):
    """Plan 層文案預算預檢（Daily 驗收第 9 項）：先以 telemetry 的同一套幾何模型
    驗證 scene_payload；超預算時先自動修復（縮短文案／換版型）後重試，修不好
    才 raising SlideBudgetSkipped（由呼叫端跳過單張、繼續渲染其餘投影片）。
    回傳 (payload, budget_status, budget_actions)；budget_status 為
    ok／repaired／not_checked——not_checked 是「預算檢查跑完了，但遙測沒有量到
    任何文字元素」（chart／notebooklm 場景不建模元素），ok 只是無反證、不是
    已驗證，所以不標 ok（Daily 第五輪驗收 run 49131675876：12 張全 ok 與
    11/12 張 text_element_count: 0 並存）。修復過的 payload 標 repaired 不變：
    修復動作本身就是檢查確實跑過的證據。單張投影片絕對不能讓整支影片人間蒸發
    （run 49124385830：slide 14 低對比就終止整個 workflow、0/14 零產出）。"""
    try:
        layout = validate_scene_payload(scene_payload, slide_index)
    except CardTextBudgetError:
        repaired, actions = repair_scene_payload(scene_payload, slide_index)
        if repaired is not None:
            print("[REVIDEO_BUDGET_REPAIR] slide {} repaired: {}".format(
                int(slide_index) + 1, "; ".join(actions)))
            return repaired, "repaired", actions
        raise SlideBudgetSkipped(
            "第 {} 張投影片文案超出 42px 預算，自動修復失敗，跳過該張：{}".format(
                int(slide_index) + 1, "; ".join(actions)))
    if not int((layout or {}).get("element_count") or 0):
        return scene_payload, "not_checked", [
            "預算檢查無量測元素支撐（text_element_count=0；chart／notebooklm "
            "場景遙測不建模文字元素），結論標 not_checked 而非 ok"]
    return scene_payload, "ok", []



def _chart_from_cards(cards):
    """cards 數值合成 chart points（2026-12-23 早上審計）。

    好書/story slides 幾乎不帶 scene.chart，TSX bar 分支永遠進不去；
    cards 已有真實數值時合成 points（不編造：只用 card 原值）。
    """
    points = []
    for c in cards or []:
        if not isinstance(c, dict):
            continue
        raw = c.get("value", c.get("numeric_value"))
        try:
            number = float(str(raw).replace(",", "").replace("%", "").strip())
        except (TypeError, ValueError):
            continue
        if not math.isfinite(number):
            continue
        points.append({
            "label": _text(c.get("label") or c.get("title") or c.get("name"), 28),
            "value": number,
            "display": _text(c.get("display") or raw, 24),
        })
    if len(points) < 2:
        return {"unit": "", "points": []}
    return {"unit": "", "points": points[:5]}


def _technique_payload(scene, cards):
    """動態選簡報技巧帶進 Revideo payload（2026-12-23 盤點修復）。

    以前 payload 不帶技巧名，54+34 技巧池在好書/story 正式路徑
    完全不參與。現在依 scene 內容組 spec 走 choose_for_line
    （歷史罰分輪替），失敗回空 dict 不擋片。
    2026-12-23 早上審計：產線不再寫死 "book"（story/beginner
    各走自己的子集與歷史）；spec 帶真實內文與 is_share/is_trend，
    overlay 資格與 share/trend 技巧才選得到。
    """
    try:
        from media.presentation_capability import (
            choose_for_line, resolve_story_line)
        series = []
        for c in cards or []:
            if not isinstance(c, dict):
                continue
            raw = c.get("value", c.get("numeric_value"))
            try:
                number = float(str(raw).replace(",", "").replace("%", "").strip())
            except (TypeError, ValueError):
                continue
            item = {"label": str(c.get("label") or c.get("title") or ""),
                    "value": number}
            if c.get("time") or c.get("date"):
                item["time_label"] = str(c.get("time") or c.get("date"))
            series.append(item)
        title = str(scene.get("title") or scene.get("headline") or "")
        body_text = _text(scene.get("body") or scene.get("summary")
                          or scene.get("lines") or scene.get("highlights"), 400)
        spec = {"title_zh": title,
                "text": body_text or title,
                "series": series,
                "events": scene.get("events") or [],
                "is_share": "%" in title or any(
                    "%" in str(c.get("value") or "") for c in (cards or [])
                    if isinstance(c, dict)),
                "is_trend": len(series) >= 3 and all(
                    item.get("time_label") for item in series)}
        line = resolve_story_line(scene.get("presentation_line"))
        pick = choose_for_line(line, spec)
        return {"combo": pick.get("combo", ""),
                "chartType": pick.get("chart_type", ""),
                "layout": pick.get("layout", ""),
                "overlayTechniques": pick.get("overlay_techniques") or []}
    except Exception:
        return {}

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
    supporting_source = design.get("supporting_points")
    if not supporting_source:
        supporting_source = [value for value in (design.get("excerpt"), design.get("takeaway")) if value]
    if not supporting_source:
        supporting_source = scene.get("highlights") or scene.get("lines") or scene.get("source_sections") or []
    direction = scene.get("visual_direction") or {}
    manual_media = scene.get("_book_manual_media") or {}
    overlay = None
    if media_role in ("broll", "book_manual"):
        # 文字疊層（標題、重點、逐句口播重點）在 Python 端先排版與配時，
        # Revideo 只負責照計畫繪製，版面遙測也驗證同一份計畫。
        from media.slide_overlay_plan import build_overlay_plan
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
        )
    return {
        "overlay": overlay,
        "manualWindows": [
            {
                "start": round(float(row.get("start") or 0.0), 3),
                "end": round(float(row.get("end") or 0.0), 3),
                "motion": str(row.get("motion") or "evidence"),
            }
            for row in (manual_media.get("windows") or []) if isinstance(row, dict)
        ],
        "manualGapFill": bool(manual_media.get("gap_fill")),
        "title": _checked_title(scene),
        "body": _text(body, 220),
        "layout": layout,
        "role": _text(direction.get("narrative_role") or scene.get("narrative_role"), 32),
        "motion": _text(direction.get("motion") or scene.get("motion"), 32),
        "revealMotion": _text(direction.get("reveal_motion") or scene.get("reveal_motion"), 32),
        "visualBeat": _text(direction.get("visual_beat") or scene.get("visual_beat"), 48),
        "mediaRole": media_role,
        # 亮底卡片（第五輪亮度修復）：原生文字場景沒有 B-roll 遮蓋，卡片與
        # 畫布都用深底時全片平均亮度掉到 40 以下（run 49108840641：36.98）。
        # media_role == "native" 的場景在 episode.tsx 用較亮的卡片底色
        # #3a4f6e（亮度約 77）取代深色卡片，把亮度拉回 40 以上；有 B-roll
        # 的場景不走這條（B-roll 本身決定亮度）。
        "brightCard": media_role == "native",
        "mediaComposition": _text(direction.get("media_composition") or scene.get("media_composition") or "full_bleed", 24),
        "source": _text(design.get("source") or scene.get("source") or scene.get("source_name"), 90),
        "quote": _text(
            design.get("quote") or design.get("headline") or scene.get("quote")
            or scene.get("headline") or body, 220
        ),
        "supporting": _items(supporting_source, 4),
        "cards": _items(cards),
        "chart": (_chart_payload(scene.get("chart"))
                  if _chart_payload(scene.get("chart"))["points"]
                  else _chart_from_cards(cards)),
        "technique": _technique_payload(scene, cards),
        "steps": _items(steps),
        "events": _items(events),
        "left": [_text(item, 90) for item in left[:3]] if isinstance(left, list) else [],
        "right": [_text(item, 90) for item in right[:3]] if isinstance(right, list) else [],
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
            path = playwright.chromium.executable_path
            if path and os.path.isfile(path):
                return path
    except Exception:
        pass
    # Playwright 下載的 Chromium 在本環境被政策擋下（不下載、無安全更新）：
    # 改用沙盒映像的 Chromium（持續更新），走 hatch-chromium-sandbox。
    # render.mjs 另以 pipe: true 啟動它（--remote-debugging-port 在此無網路）。
    candidate = os.getenv("CHROMIUM_EXECUTABLE_PATH") or os.getenv("PUPPETEER_EXECUTABLE_PATH")
    if candidate and os.path.isfile(candidate):
        return candidate
    sandbox = "/opt/hatch/bin/hatch-chromium-sandbox"
    if os.path.isfile(sandbox):
        return sandbox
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
            # duration 拉滿該段口播時，估計秒數可能略超實際語速；
            # 以下一素材錨點起點截斷（畫面停滿口播、交界不重疊），
            # 不再整幕 fail（2026-12-22 新手第3堂截圖停留修復）。
            previous["end"] = current["start"]
            previous["duration"] = max(0.5, previous["end"] - previous["start"])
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


def _compose_manual_visual_timeline(engine_dir, schedule, duration, *, panel_size=(720, 600), gap_fill_path=None):
    """把同一幕的人工圖片／影片合成一支靜音時間軸影片。

    回傳 {"path": 影片路徑, "gap_fill": 空檔是否已用 B-roll 補滿}；沒有素材時回傳 None。
    """
    if not schedule:
        return None
    panel_size = (max(2, int(panel_size[0]) // 2 * 2), max(2, int(panel_size[1]) // 2 * 2))
    target_dir = engine_dir / "public" / "production-assets"
    target_dir.mkdir(parents=True, exist_ok=True)
    staged = []
    for row in schedule:
        item = row["asset"]
        source = str(item.get("path") or "").strip()
        if not source or not os.path.isfile(source):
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


def _build_slide_audit(scene_payload, text_layout, pixel_audit, slide_index, layout,
                       title_text, media_role, source_media, manual_gap_fill,
                       budget_status, budget_actions, actual_frames, fps=30):
    """組裝一張投影片的 layout audit 列（render_revideo_slide 成功路徑）。

    獨立成函式，讓降級演練不依賴 node 渲染也能以真實輸入驗證 audit 列：
    量測空殼守衛——遙測沒量到任何文字元素時 layout_check=not_checked、
    passed=False（「沒量到」不是「通過」，Daily 第五輪驗收 run 49131675876）；
    budget_status 照實記錄 ok／repaired／not_checked（skipped 由主迴圈寫佔位列）。
    """
    overflow_details = [
        {"code": finding, "message": finding}
        for finding in (text_layout.get("overflow_findings") or [])
    ]
    layout_check = text_layout.get("measurement_status") or (
        "checked" if int(text_layout.get("element_count") or 0) else "not_checked")
    layout_check_reason = (
        None if layout_check == "checked" else
        "遙測未量到任何文字元素（text_element_count=0；chart／notebooklm "
        "場景不建模文字元素），版面未經驗證")
    overlay_plan = scene_payload.get("overlay") or {}
    title_font_size = int(overlay_plan.get("titleFontSize") or (
        36 if len(title_text) > 36 else 42 if len(title_text) > 28 else 48 if len(title_text) > 18 else 58
    ))
    return {
        "text_layout": text_layout,
        "slide": int(slide_index),
        "passed": layout_check == "checked",
        "layout_check": layout_check,
        "layout_check_reason": layout_check_reason,
        "renderer": "revideo",
        "renderer_version": REVIDEO_RENDERER_VERSION,
        "audio_policy": "source_audio_stripped; final narration mixed by existing FFmpeg pipeline",
        "slide_metadata": {
            "effective_layout": layout, "renderer": "revideo", "title": title_text,
        },
        # 預算降級紀錄（run 49124385830 教訓）：ok＝原 payload 通過；
        # repaired＝自動修復（縮短／換版型）後通過；not_checked＝預算檢查跑完了、
        # 但遙測沒有量到任何文字元素、結論無量測支撐；skipped＝修復失敗跳過單張
        # （由主迴圈寫佔位影片＋skip audit row，本函式不產出此狀態）。
        "budget_status": budget_status,
        "budget_actions": budget_actions,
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
            raise RuntimeError("人工圖片／影片素材時間軸合成失敗")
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
    try:
        scene_payload = _scene_payload(scene_data, target_duration, media_url, reveal_seconds, media_role)
    except CardTextBudgetError:
        # _checked_title：標題 >48 字會在 payload 階段 raising。截短標題後重試
        # 一次（不再讓標題問題終止整輪）；截不掉才跳過單張。
        raw_title = str(scene_data.get("title") or scene_data.get("big") or "")
        shortened = _shorten_at_clause(raw_title, TITLE_MAX_CHARS)
        if not shortened or shortened == raw_title:
            raise SlideBudgetSkipped(
                "第 {} 張投影片標題超出 42px 預算且無法截短，跳過該張：{!r}".format(
                    int(slide_index) + 1, raw_title[:60]))
        scene_data["title"] = shortened
        scene_payload = _scene_payload(scene_data, target_duration, media_url, reveal_seconds, media_role)
    # Plan 層文案預算預檢（Daily 驗收第 9 項）：在呼叫 node render 之前，
    # 先以 telemetry 的同一套幾何模型驗證 scene_payload——超預算時先自動修復
    # （縮短文案／換版型），修不好才跳過單張（SlideBudgetSkipped），絕不放行
    # 到 render 才由 episode.tsx throw，也絕不因單張失敗終止整輪。
    # render 後仍保留同一組幾何檢查作第二道防線（同一份 payload、同一函式，
    # plan 層通過即不會觸發）。
    scene_payload, budget_status, budget_actions = _validate_or_repair_payload(
        scene_payload, slide_index)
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
        subprocess.run(
            ["node", str(render_script), str(payload_path)],
            cwd=str(engine_dir), env=env, check=True, timeout=timeout,
        )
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
    text_layout = build_revideo_text_layout(scene_payload, int(slide_index) + 1)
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
    geometry_failures = (
        text_layout.get("empty_required_content")
        or text_layout.get("overlap_count", 0)
        or text_layout.get("overflow_findings")
        or text_layout.get("small_text_count", 0)
        or text_layout.get("low_contrast_count", 0)
        or text_layout.get("unknown_contrast_count", 0)
    )
    # 量測空殼守衛（Daily 第五輪驗收 run 49131675876）：遙測沒量到任何文字元素
    # 時，本列不得判 passed——「沒量到」不是「通過」。layout_check 明確標示
    # checked／not_checked；passed 只有量到元素且幾何檢查全過才為 True。
    # 幾何失敗列同樣標示：失敗本身即是量測結果（有元素才量得到失敗）。
    layout_check = text_layout.get("measurement_status") or (
        "checked" if int(text_layout.get("element_count") or 0) else "not_checked")
    layout_check_reason = (
        None if layout_check == "checked" else
        "遙測未量到任何文字元素（text_element_count=0；chart／notebooklm "
        "場景不建模文字元素），版面未經驗證")
    if geometry_failures:
        failure_audit = {
            "slide": int(slide_index), "passed": False,
            "layout_check": layout_check,
            "layout_check_reason": layout_check_reason,
            "renderer": "revideo",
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
            + json.dumps({
                "empty_required_content": text_layout.get("empty_required_content") or [],
                "overlap_count": text_layout.get("overlap_count", 0),
                "overflow_findings": text_layout.get("overflow_findings") or [],
                "small_text_count": text_layout.get("small_text_count", 0),
                "low_contrast_count": text_layout.get("low_contrast_count", 0),
                "unknown_contrast_count": text_layout.get("unknown_contrast_count", 0),
            }, ensure_ascii=False)
        )
    audit = _build_slide_audit(
        scene_payload, text_layout, pixel_audit, slide_index, layout,
        title_text, media_role, source_media, manual_gap_fill,
        budget_status, budget_actions, actual_frames, fps)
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
        "media": audit["media"]["source"], "budget_status": budget_status,
        "elapsed_seconds": round(elapsed, 2),
        "output": str(output_path),
    }, ensure_ascii=False))
    return str(output_path)
