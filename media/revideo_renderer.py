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


REVIDEO_RENDERER_VERSION = "revideo-0.11.0-scene-v2"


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
    return str(
        direction.get("layout") or scene.get("layout") or scene.get("layout_type")
        or scene.get("slide_type") or "evidence"
    ).strip().lower()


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
    return {
        "title": _text(scene.get("title") or scene.get("big") or scene.get("chapter_title") or "本集重點", 64),
        "body": _text(body, 220),
        "layout": layout,
        "role": _text(direction.get("narrative_role") or scene.get("narrative_role"), 32),
        "motion": _text(direction.get("motion") or scene.get("motion"), 32),
        "revealMotion": _text(direction.get("reveal_motion") or scene.get("reveal_motion"), 32),
        "visualBeat": _text(direction.get("visual_beat") or scene.get("visual_beat"), 48),
        "mediaRole": media_role,
        "source": _text(design.get("source") or scene.get("source") or scene.get("source_name"), 90),
        "quote": _text(
            design.get("quote") or design.get("headline") or scene.get("quote")
            or scene.get("headline") or body, 220
        ),
        "supporting": _items(supporting_source, 4),
        "cards": _items(cards),
        "chart": _chart_payload(scene.get("chart")),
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
                    video_filter = f"scale={panel_width}:{panel_height}:force_original_aspect_ratio=decrease,pad={panel_width}:{panel_height}:(ow-iw)/2:(oh-ih)/2:color=black"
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
                image_filter = f"scale={panel_width}:{panel_height}:force_original_aspect_ratio=decrease,pad={panel_width}:{panel_height}:(ow-iw)/2:(oh-ih)/2:color=black"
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


def _compose_manual_visual_timeline(engine_dir, schedule, duration):
    """Compose multiple manually selected images/videos into one silent side-panel timeline."""
    if not schedule:
        return None
    target_dir = engine_dir / "public" / "production-assets"
    target_dir.mkdir(parents=True, exist_ok=True)
    staged = []
    for row in schedule:
        item = row["asset"]
        source = str(item.get("path") or "").strip()
        if not source or not os.path.isfile(source):
            raise RuntimeError("人工指定素材不存在：" + (str(item.get("id") or source) or "(empty path)"))
        staged_path = _copy_media(
            engine_dir, source,
            source_start_seconds=item.get("source_start_seconds", 0),
            source_end_seconds=item.get("source_end_seconds"),
            panel=True, fit=item.get("fit", "contain"),
        )
        if not staged_path:
            raise RuntimeError("人工指定素材格式不支援：" + str(item.get("id") or source))
        staged.append((row, engine_dir / "public" / staged_path.lstrip("/")))

    segments = []
    cursor = 0.0
    for row, staged_path in staged:
        if row["start"] > cursor + 0.01:
            segments.append(("gap", None, row["start"] - cursor))
        segments.append(("media", staged_path, row["duration"]))
        cursor = row["end"]
    total = max(0.5, float(duration))
    if cursor < total - 0.01:
        segments.append(("gap", None, total - cursor))

    command = ["ffmpeg", "-y"]
    filters = []
    labels = []
    for index, (kind, path, seconds) in enumerate(segments):
        if kind == "gap":
            command.extend([
                "-f", "lavfi", "-t", f"{seconds:.3f}",
                "-i", "color=c=0x080d16:s=720x600:r=30",
            ])
        elif _media_type(str(path)) == "image":
            command.extend([
                "-loop", "1", "-framerate", "30", "-t", f"{seconds:.3f}",
                "-i", str(path),
            ])
        else:
            command.extend(["-stream_loop", "-1", "-i", str(path)])
        label = f"manual{index}"
        filters.append(
            f"[{index}:v]scale=720:600:force_original_aspect_ratio=decrease,"
            f"pad=720:600:(ow-iw)/2:(oh-ih)/2:color=0x080d16,"
            f"setsar=1,fps=30,trim=duration={seconds:.3f},"
            f"setpts=PTS-STARTPTS[{label}]"
        )
        labels.append(f"[{label}]")
    if not labels:
        return None
    filters.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0[outv]")
    digest = hashlib.sha256(json.dumps([
        {"id": row["asset"].get("id"), "start": round(row["start"], 3),
         "duration": round(row["duration"], 3), "path": str(path)}
        for row, path in staged
    ], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:18]
    output = target_dir / (digest + ".manual-timeline.mp4")
    command.extend([
        "-filter_complex", ";".join(filters), "-map", "[outv]", "-an",
        "-t", f"{total:.3f}", "-r", "30", "-c:v", "libx264",
        "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(output),
    ])
    subprocess.run(command, check=True, capture_output=True, timeout=max(120, int(total * 4)))
    if not output.is_file() or output.stat().st_size < 1024:
        raise RuntimeError("FFmpeg 未產生有效的多素材時間軸影片")
    return str(output)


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
    if manual_assets:
        schedule = _manual_asset_schedule(manual_assets, duration)
        if len(schedule) > 1:
            composite_path = _compose_manual_visual_timeline(engine_dir, schedule, duration)
            manual_media = {
                "id": "manual_visual_timeline",
                "path": composite_path,
                "media_type": "video",
                "start_seconds": 0,
                "duration_seconds": float(duration),
                "position": schedule[0]["asset"].get("position") or "right",
                "fit": "contain",
                "source_start_seconds": 0,
                "source_end_seconds": None,
            }
        else:
            manual_media = dict(schedule[0]["asset"])
            manual_media["start_seconds"] = schedule[0]["start"]
            manual_media["duration_seconds"] = schedule[0]["duration"]
        manual_path = str(manual_media.get("path") or "").strip()
        if not manual_path or not os.path.isfile(manual_path):
            raise RuntimeError("人工圖片／影片素材不存在：" + (manual_path or "(empty path)"))
        scene_data["_visual_asset_path"] = manual_path
        scene_data["_visual_asset_source"] = "book_manual"
        scene_data["_book_manual_media"] = manual_media
    source_media, media_role = _select_source_media(scene_data, broll_path)
    if media_role == "book_manual":
        manual_layout = str((manual_media or {}).get("position") or "right")
        if manual_layout in {"full_background", "full_overlay"}:
            manual_panel_size = (1920, 1080)
        elif manual_layout in {"left_wide", "right_wide"}:
            manual_panel_size = (940, 660)
        else:
            manual_panel_size = (720, 600)
        media_url = _copy_media(
            engine_dir,
            source_media,
            source_start_seconds=(manual_media or {}).get("source_start_seconds", 0),
            source_end_seconds=(manual_media or {}).get("source_end_seconds"),
            panel=True,
            fit=(manual_media or {}).get("fit", "contain"),
            panel_size=manual_panel_size,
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
    pixel_audit_available = bool(pixel_audit.get("available"))
    record_stage("slide_text_layout", 0, slide=int(slide_index) + 1, renderer="revideo",
        element_count=text_layout["element_count"], elements=text_layout["elements"],
        low_contrast_count=text_layout["low_contrast_count"],
        unknown_contrast_count=text_layout["unknown_contrast_count"],
        text_overlap_count=text_layout["overlap_count"],
        text_overlap_pairs=text_layout["overlap_pairs"],
        empty_required_content=text_layout["empty_required_content"])
    from media.slide_layout_telemetry import append_stage_layout_summary
    append_stage_layout_summary()
    if not pixel_audit_available:
        unavailable_audit = {
            "slide": int(slide_index), "passed": False, "renderer": "revideo",
            "layout": layout, "title": title_text, "media_role": media_role,
            "pixel_audit": pixel_audit, "text_layout": text_layout,
        }
        if audit_path:
            audit_directory = os.path.dirname(os.path.abspath(audit_path))
            os.makedirs(audit_directory, exist_ok=True)
            with open(audit_path, "a", encoding="utf-8") as audit_file:
                audit_file.write(json.dumps(unavailable_audit, ensure_ascii=False) + "\n")
            append_layout_summary(audit_path, text_layout)
        raise RuntimeError(
            "Revideo production pixel audit is unavailable; refusing to publish an unverified scene: "
            + ", ".join(pixel_audit.get("warnings", []))
        )
    if pixel_audit.get("passed") is not True or text_layout.get("empty_required_content"):
        # Persist the failed frame evidence before raising. Previously this branch
        # raised before the normal audit JSONL write, leaving only warning names in
        # Actions logs and making the root cause impossible to diagnose afterwards.
        failure_audit = {
            "slide": int(slide_index),
            "passed": False,
            "renderer": "revideo",
            "renderer_version": REVIDEO_RENDERER_VERSION,
            "layout": layout,
            "title": title_text,
            "media_role": media_role,
            "pixel_audit": pixel_audit,
            "text_layout": text_layout,
        }
        failure_line = "[REVIDEO_PIXEL_AUDIT_FAILURE] " + json.dumps(
            failure_audit, ensure_ascii=False
        )
        print(failure_line)
        if audit_path:
            audit_directory = os.path.dirname(os.path.abspath(audit_path))
            os.makedirs(audit_directory, exist_ok=True)
            with open(audit_path, "a", encoding="utf-8") as audit_file:
                audit_file.write(json.dumps(failure_audit, ensure_ascii=False) + "\n")
            append_layout_summary(audit_path, text_layout)
        audit_summary = {
            "warnings": pixel_audit.get("warnings", []),
            "text_bbox": pixel_audit.get("text_bbox"),
            "text_bottom_ratio": pixel_audit.get("text_bottom_ratio"),
            "small_text_count": pixel_audit.get("small_text_count", 0),
            "minimum_glyph_height_px_estimate": pixel_audit.get("minimum_glyph_height_px_estimate"),
            "ocr_text_items": (pixel_audit.get("ocr_text_items") or [])[:12],
        }
        raise RuntimeError(
            "Revideo production visual/content audit failed for slide {}: {}".format(
                slide_index, ", ".join(pixel_audit.get("warnings", [])) or "rendered text/geometry validation failed"
            ) + " | empty_content=" + json.dumps(text_layout.get("empty_required_content") or [], ensure_ascii=False) + " | evidence=" + json.dumps(audit_summary, ensure_ascii=False)
        )
    overflow_details = [
        {"code": warning, "message": warning}
        for warning in pixel_audit.get("warnings", [])
        if warning in {
            "text_near_frame_edge",
            "text_overlaps_bottom_subtitle_safe_zone",
            "native_slide_text_not_detected",
        }
    ]
    title_font_size = 36 if len(title_text) > 36 else 42 if len(title_text) > 28 else 48 if len(title_text) > 18 else 58
    audit = {
        "text_layout": text_layout,
        "slide": int(slide_index),
        "passed": pixel_audit.get("passed") is not False,
        "renderer": "revideo",
        "renderer_version": REVIDEO_RENDERER_VERSION,
        "audio_policy": "source_audio_stripped; final narration mixed by existing FFmpeg pipeline",
        "slide_metadata": {
            "effective_layout": layout, "renderer": "revideo", "title": title_text,
        },
        "typography": {
            "title_font_size": title_font_size,
            "text_engine": "revideo",
            "measurement": (
                "rendered_frame_tesseract_ocr" if pixel_audit_available
                else "declared_scene_style_not_pixel_sampling"
            ),
            "ocr_word_count": pixel_audit.get("ocr_word_count", 0),
            "ocr_text_items": pixel_audit.get("ocr_text_items", []),
            "ocr_confidence_mean": pixel_audit.get("ocr_confidence_mean"),
            "minimum_glyph_height_px_estimate": pixel_audit.get("minimum_glyph_height_px_estimate"),
            "median_glyph_height_px_estimate": pixel_audit.get("median_glyph_height_px_estimate"),
            "small_text_count": pixel_audit.get("small_text_count", 0),
        },
        "occupancy": {
            "text_occupied_bbox_ratio": pixel_audit.get("text_occupied_bbox_ratio"),
            "text_bottom_ratio": pixel_audit.get("text_bottom_ratio"),
            "text_bbox": pixel_audit.get("text_bbox"),
            "edge_risk": pixel_audit.get("edge_risk", False),
            "subtitle_safe_zone_overlap": pixel_audit.get("subtitle_safe_zone_overlap", False),
            "content_bottom_ratio": pixel_audit.get("text_bottom_ratio"),
            "safe_bottom_ratio": 0.80,
            "measurement": (
                "actual_rendered_frame_ocr_bbox" if pixel_audit_available
                else "fixed_scene_contract_not_pixel_sampling"
            ),
        },
        "topic_alignment": {
            "topic_reference": title_text,
            "status": "review_topic_relevance",
            "method": "not_semantically_verified_by_renderer",
            "topic_terms_checked": 0,
            "matched_terms": [],
        },
        "audit_method": (
            "revideo_tesseract_pixel_sample" if pixel_audit_available
            else "revideo_fixed_geometry_contract"
        ),
        "pixel_audit": pixel_audit,
        "overflowDetails": overflow_details,
        "quality_scope": (
            "render_integrity_actual_frame_ocr_bbox_and_declared_geometry"
            if pixel_audit_available else "render_integrity_and_declared_geometry_only"
        ),
        "media": {"source": media_role, "media_type": _media_type(source_media)},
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
