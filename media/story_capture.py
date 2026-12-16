"""Shared Revideo/Playwright scene rendering and FFmpeg capture for Daily and Mini Story."""

import json
import math
import os
import subprocess
import tempfile
import time

import media_engine
from media.story_slides import _slide_html, resolve_story_layout_variant
from media.production_telemetry import record_stage
from media.browser_capture import BrowserVideoCapture
from media.slide_capture import _capture_speed


MAIN_W = media_engine.MAIN_VIDEO_WIDTH
MAIN_H = media_engine.MAIN_VIDEO_HEIGHT
FPS = media_engine.VIDEO_FPS


def _story_frame_count(duration, fps=None):
    """Return the nearest frame-aligned length for one narrated slide."""
    fps = max(1, int(fps or FPS))
    seconds = max(0.1, float(duration))
    return max(1, int(math.floor(seconds * fps + 0.5)))


def _story_frame_counts(durations, fps=None):
    """Distribute rounding at cumulative boundaries so slide frames sum to episode target."""
    fps = max(1, int(fps or FPS))
    counts = []
    elapsed = 0.0
    previous_boundary = 0
    for duration in durations or []:
        elapsed += max(0.0, float(duration or 0.0))
        boundary = int(math.floor(elapsed * fps + 0.5))
        count = boundary - previous_boundary
        if count < 1:
            count = 1
            boundary = previous_boundary + count
        counts.append(count)
        previous_boundary = boundary
    return counts


def _capture_offset_from_recording_duration(recording_duration, record_seconds, capture_speed):
    """Anchor trim to the actual browser recording end, not Python wall-clock timing."""
    speed = max(1.0, min(2.0, float(capture_speed)))
    capture_window = max(0.1, float(record_seconds) / speed)
    return max(0.0, float(recording_duration) - capture_window)


def _probe_recording_duration(path):
    """Read the browser recording's actual duration before choosing its trim offset."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ],
        check=True, capture_output=True, text=True, timeout=30,
    )
    duration = float(result.stdout.strip())
    if not math.isfinite(duration) or duration <= 0:
        raise RuntimeError(f"Browser recording duration is invalid: {path} ({duration})")
    return duration


def _probe_video_frame_count(path):
    """Count decodable frames so timestamp gaps cannot accumulate unnoticed."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-count_frames", "-show_entries", "stream=nb_read_frames",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ],
        check=True, capture_output=True, text=True, timeout=30,
    )
    frames = int(result.stdout.strip() or 0)
    if frames <= 0:
        raise RuntimeError(f"Video has no decodable frames: {path}")
    return frames


def _build_story_capture_filter(capture_offset, record_seconds, capture_speed, duration, *, width=None, height=None, fps=None, frame_count=None):
    """Trim browser setup and retime capture to a deterministic frame-aligned duration."""
    width = int(width or MAIN_W)
    height = int(height or MAIN_H)
    fps = max(1, int(fps or FPS))
    speed = max(1.0, min(2.0, float(capture_speed)))
    target_frames = max(1, int(frame_count)) if frame_count is not None else _story_frame_count(duration, fps)
    target_duration = target_frames / fps
    return (
        f"trim=start={max(0.0, float(capture_offset)):.6f}:duration={max(0.1, float(record_seconds) / speed):.6f},"
        f"setpts={speed:.6f}*(PTS-STARTPTS),fps={fps},"
        f"scale={width}:{height}:flags=lanczos,"
        "tpad=stop_mode=clone:stop_duration=1,"
        f"trim=duration={target_duration:.6f},format=yuv420p"
    )


def concat_story_segments(segment_paths, output_path, target_frame_count, *, frame_counts=None, fps=None, crf="20", width=None, height=None):
    """Rebuild one CFR stream from segments using explicit per-segment timeline durations."""
    paths = [os.fspath(path) for path in (segment_paths or [])]
    if not paths:
        raise ValueError("Mini Story 沒有可串接的影片片段。")
    fps = max(1, int(fps or FPS))
    target_frames = max(1, int(target_frame_count))
    width = int(width or MAIN_W)
    height = int(height or MAIN_H)
    expected_counts = [max(1, int(value)) for value in (frame_counts or [])]
    if len(expected_counts) != len(paths) or sum(expected_counts) != target_frames:
        raise ValueError(
            "Mini Story 每段影格數必須與片段數及總影格數一致："
            f"segments={len(paths)}, counts={len(expected_counts)}, "
            f"sum={sum(expected_counts)}, target={target_frames}"
        )
    missing = [path for path in paths if not os.path.isfile(path) or os.path.getsize(path) <= 0]
    if missing:
        raise FileNotFoundError("Mini Story 串接缺少片段：" + ", ".join(missing[:5]))

    # Validate each segment before concatenation. Only a small frame correction
    # is acceptable; large deficits must fail at their source slide, not be
    # hidden by freezing the final frame of the episode.
    frame_corrections = []
    for index, (path, expected) in enumerate(zip(paths, expected_counts)):
        actual = _probe_video_frame_count(path)
        correction = expected - actual
        if correction < 0 or correction > 3:
            raise RuntimeError(
                f"Mini Story 第 {index + 1} 個片段影格差距過大："
                f"expected={expected}, actual={actual}, "
                "只允許每段最多補足 3 個缺少影格，不接受超額影格。"
            )
        frame_corrections.append(correction)

    list_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".concat.txt", delete=False
        ) as handle:
            list_path = handle.name
            for path, frames in zip(paths, expected_counts):
                absolute = os.path.abspath(path).replace(os.sep, "/")
                if "'" in absolute or "\n" in absolute:
                    raise ValueError("Mini Story 影片路徑不可包含單引號或換行。")
                handle.write(f"file '{absolute}'\n")
                handle.write(f"duration {frames / float(fps):.9f}\n")

        expected_duration = target_frames / float(fps)
        filters = (
            f"fps={fps},scale={width}:{height}:flags=lanczos,setsar=1,"
            f"trim=end_frame={target_frames},setpts=N/({fps}*TB),format=yuv420p"
        )
        command = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
            "-vf", filters, "-frames:v", str(target_frames),
            "-an", "-r", str(fps), "-c:v", "libx264",
            "-preset", "ultrafast", "-crf", str(crf),
            "-pix_fmt", "yuv420p", output_path,
        ]
        started = time.monotonic()
        subprocess.run(command, check=True)
        probe = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-count_frames", "-show_entries", "stream=nb_read_frames,duration",
                "-of", "json", output_path,
            ],
            check=True, capture_output=True, text=True,
        )
        metadata = json.loads(probe.stdout or "{}")
        streams = metadata.get("streams") or []
        if not streams:
            raise RuntimeError("Mini Story 串接後影片沒有可讀取的影像串流。")
        actual_frames = int(streams[0].get("nb_read_frames") or 0)
        actual_duration = float(streams[0].get("duration") or 0.0)
        record_stage(
            "story_frame_accurate_concat",
            time.monotonic() - started,
            segment_count=len(paths),
            expected_frames=target_frames,
            actual_frames=actual_frames,
            expected_duration=round(expected_duration, 6),
            actual_duration=round(actual_duration, 6),
            frame_corrections=frame_corrections,
        )
        if actual_frames != target_frames or abs(actual_duration - expected_duration) > (0.5 / fps + 0.001):
            raise RuntimeError(
                "Mini Story 影格精確串接驗證失敗："
                f"expected={target_frames} frames/{expected_duration:.3f}s, "
                f"actual={actual_frames} frames/{actual_duration:.3f}s"
            )
        return output_path
    finally:
        if list_path and os.path.exists(list_path):
            os.remove(list_path)


def _serialize_layout_audit(layout_audit):
    """Serialize browser layout diagnostics as valid UTF-8-friendly JSON."""
    return json.dumps(layout_audit, ensure_ascii=False)


BROLL_READY_TIMEOUT_MS = 12000
BROLL_PLAY_TIMEOUT_MS = 4000
BROLL_IMAGE_READY_TIMEOUT_MS = 4000


def _broll_video_state(page):
    """Return browser decode diagnostics without allowing diagnostics to mask capture errors."""
    try:
        return page.evaluate("""() => {
          const video = document.querySelector('video.broll, .visual-panel__media video');
          if (!video) return {present:false};
          return {
            present:true, readyState:video.readyState, networkState:video.networkState,
            width:video.videoWidth, height:video.videoHeight,
            currentTime:Number(video.currentTime.toFixed(3)),
            duration:Number.isFinite(video.duration) ? Number(video.duration.toFixed(3)) : null,
            error:video.error ? {code:video.error.code, message:video.error.message || ''} : null
          };
        }""")
    except Exception as error:
        return {"present":None, "diagnostic_error":type(error).__name__}


def _wait_for_broll_video(page):
    """Wait for decoded frames or an explicit media error, then confirm playback advances."""
    page.wait_for_function(
        "() => { const v = document.querySelector('video.broll, .visual-panel__media video'); "
        "return !!v && (v.readyState >= 2 || !!v.error); }",
        timeout=BROLL_READY_TIMEOUT_MS,
    )
    state = _broll_video_state(page)
    if state.get("error"):
        raise RuntimeError(f"B-roll decode error: {state['error']}")
    if not state.get("present") or state.get("readyState", 0) < 2:
        raise RuntimeError(f"B-roll did not reach decoded-frame state: {state}")
    page.evaluate("() => document.querySelector('video.broll, .visual-panel__media video').play()")
    page.wait_for_function(
        "() => { const v = document.querySelector('video.broll, .visual-panel__media video'); "
        "return !!v && (v.currentTime > 0.15 || !!v.error); }",
        timeout=BROLL_PLAY_TIMEOUT_MS,
    )
    state = _broll_video_state(page)
    if state.get("error"):
        raise RuntimeError(f"B-roll playback error: {state['error']}")
    if state.get("currentTime", 0.0) <= 0.15:
        raise RuntimeError(f"B-roll playback did not advance: {state}")
    return state


def _wait_for_broll_image(page):
    """Wait for an embedded photo to finish decoding before the browser recording starts."""
    page.wait_for_function(
        "() => { const img = document.querySelector('img.broll, .visual-panel__media img'); "
        "return !!img && img.complete && img.naturalWidth > 0 && img.naturalHeight > 0; }",
        timeout=BROLL_IMAGE_READY_TIMEOUT_MS,
    )
    state = page.evaluate("""() => {
      const img = document.querySelector('img.broll, .visual-panel__media img');
      return img ? {
        present:true, media_type:"image", complete:img.complete,
        width:img.naturalWidth, height:img.naturalHeight
      } : {present:false, media_type:"image"};
    }""")
    if not state.get("present") or not state.get("width") or not state.get("height"):
        raise RuntimeError(f"B-roll image decode failed: {state}")
    return state


def render_slide_video(idx, slide, dur_sec, reveal_seconds, broll_path, browser, page_label, coin_context='', frame_count=None, output_path=None, audit_path=None, line=None):
    total_started_at = time.monotonic()
    capture_speed = _capture_speed()
    target_frame_count = (
        max(1, int(frame_count))
        if frame_count is not None else _story_frame_count(dur_sec, FPS)
    )
    out_mp4 = output_path or f"story_p{idx}.mp4"
    if os.getenv("REVIDEO_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}:
        from media.revideo_renderer import render_revideo_slide
        return render_revideo_slide(
            slide, dur_sec, broll_path, out_mp4, idx,
            reveal_seconds=reveal_seconds,
            frame_count=target_frame_count, audit_path=audit_path,
        )
    from media.presentation_capability import resolve_story_line
    html_doc = _slide_html(slide, reveal_seconds, broll_path, page_label, dur_sec, coin_context=coin_context, line=resolve_story_line(line))
    record_seconds = dur_sec + 0.6
    with BrowserVideoCapture(
        browser,
        viewport={"width": MAIN_W, "height": MAIN_H},
        record_video_size={"width": MAIN_W, "height": MAIN_H},
        device_scale_factor=1,
        prefix=f"story_slide_{idx}_",
    ) as capture:
        record_dir = capture.record_dir
        page = capture.page
        video = capture.video
        recording_started_at = time.monotonic()
        render_error = None
        try:
            setup_started_at = time.monotonic()
            page.set_content(html_doc, wait_until="load")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            record_stage("story_slide_browser_setup", time.monotonic() - setup_started_at, slide=idx)
            # Font loading and CSS animations can settle on a later paint even after
            # document.fonts.ready. Measure only after two rendered frames so the
            # safe-area audit does not reject transient one-pixel layout rounding.
            page.evaluate("""() => new Promise(resolve => {
              requestAnimationFrame(() => requestAnimationFrame(resolve));
            })""")
            layout_audit = page.evaluate("""(topicReference) => {
              const stage = document.querySelector(".stage");
              const content = document.querySelector(".stage .content");
              if (!stage || !content) return {passed:true, reason:"no content frame"};
              const selectors = ".big, .insight, .metric-label, .metric-value, .metric-detail, .chart-label, .chart-value, .step-text";
              const targets = [...content.querySelectorAll(selectors)];
              // Keep nested insight text spans shrinkable and wrappable even when
              // a composition/grid rule overrides their intrinsic sizing.
              const normalizeTextTargets = () => {
                for (const el of targets) {
                  const text = el.querySelector(":scope > span");
                  if (!text) continue;
                  text.style.setProperty("display", "block", "important");
                  text.style.setProperty("box-sizing", "border-box", "important");
                  text.style.setProperty("width", "100%", "important");
                  text.style.setProperty("min-width", "0", "important");
                  text.style.setProperty("max-width", "100%", "important");
                  text.style.setProperty("white-space", "normal", "important");
                  text.style.setProperty("overflow-wrap", "anywhere", "important");
                  text.style.setProperty("word-break", "break-all", "important");
                }
              };
              normalizeTextTargets();
              // Empty layout placeholders have DOM rectangles but no visible content;
              // do not let them trigger false overflow at the safe-area boundary.
              const hasRenderableContent = el => {
                const text = (el.innerText || el.textContent || "").replace(/\s+/g, "").trim();
                return text.length > 0 || !!el.querySelector("img, svg, canvas, video");
              };
              const visibleTargets = () => targets.filter(
                el => el.getClientRects().length && hasRenderableContent(el)
              );
              const safeBottom = () => stage.getBoundingClientRect().top + stage.clientHeight * 0.80;
              // Browser scroll metrics are integer-rounded while element geometry is
              // fractional. A 1px difference is normal rasterization noise, not visible
              // clipping; allow at most 3 CSS px while retaining a strict real-overflow gate.
              const geometryTolerance = 3;
              const hasClippedScrollContent = el => {
                const style = getComputedStyle(el);
                const clipsX = [style.overflow, style.overflowX]
                  .some(value => value === "hidden" || value === "clip" || value === "auto" || value === "scroll");
                const clipsY = [style.overflow, style.overflowY]
                  .some(value => value === "hidden" || value === "clip" || value === "auto" || value === "scroll");
                return (clipsX && el.scrollWidth > el.clientWidth + 2) ||
                  (clipsY && el.scrollHeight > el.clientHeight + 2);
              };
              // Vertical scroll metrics on auto-height text nodes can exceed
              // clientHeight by a few pixels because of font line-box rounding.
              // Treat vertical overflow as actionable only when the text box is
              // actually height-constrained or clips its contents. Horizontal
              // overflow remains measurable independently.
              const hasVerticalTextOverflow = el => {
                const style = getComputedStyle(el);
                const clipsY = [style.overflow, style.overflowY]
                  .some(value => value === "hidden" || value === "clip" || value === "auto" || value === "scroll");
                const hasMaxHeight = style.maxHeight !== "none";
                const hasInlineHeightConstraint = !!el.style.height && el.style.height !== "auto";
                return (clipsY || hasMaxHeight || hasInlineHeightConstraint) &&
                  el.scrollHeight > el.clientHeight + 2;
              };
              // scrollWidth can include descendants that paint outside an overflow:visible
              // card. That is not clipping by itself: audit the text span's actual box
              // against the card's content box, and use scroll metrics only when X clips.
              const hasHorizontalTextOverflow = el => {
                const style = getComputedStyle(el);
                const clipsX = [style.overflow, style.overflowX]
                  .some(value => value === "hidden" || value === "clip" || value === "auto" || value === "scroll");
                if (clipsX) return el.scrollWidth > el.clientWidth + 2;
                const text = el.querySelector(":scope > span");
                if (!text) return false;
                const cardRect = el.getBoundingClientRect();
                const textRect = text.getBoundingClientRect();
                const contentLeft = cardRect.left + el.clientLeft;
                const contentRight = contentLeft + el.clientWidth;
                return text.scrollWidth > text.clientWidth + 2 ||
                  textRect.left < contentLeft - 2 || textRect.right > contentRight + 2;
              };
              const hasTextBoxOverflow = el =>
                hasHorizontalTextOverflow(el) || hasVerticalTextOverflow(el);
              const overflows = () => {
                const contentRect = content.getBoundingClientRect();
                return hasClippedScrollContent(content) ||
                  contentRect.bottom > safeBottom() + geometryTolerance ||
                  visibleTargets().some(el => {
                    const rect = el.getBoundingClientRect();
                    return hasTextBoxOverflow(el) || hasClippedScrollContent(el) ||
                      rect.bottom > safeBottom() + geometryTolerance;
                  });
              };
              if (!stage.dataset.editorialTypographyApplied) {
                const targetsForScale = visibleTargets();
                const originalSizes = targetsForScale.map(el => [el, parseFloat(getComputedStyle(el).fontSize)]);
                for (const [el, size] of originalSizes) {
                  if (Number.isFinite(size) && size > 0) el.dataset.editorialBaseFontSize = String(size);
                }
                for (const [el, size] of originalSizes) {
                  if (!Number.isFinite(size) || size <= 0) continue;
                  const factor = el.matches(".big") ? 1.0 : 0.9;
                  el.style.setProperty("font-size", `${(size * factor).toFixed(1)}px`, "important");
                }
                stage.dataset.editorialTypographyApplied = "true";
              }
              const minSize = el => el.matches(".big") ? 20 : el.matches(".metric-value") ? 26 : 18;
              const baseFontSizes = new Map(
                visibleTargets().map(el => [
                  el,
                  parseFloat(el.dataset.editorialBaseFontSize || getComputedStyle(el).fontSize)
                ])
              );
              const shrinkByRatio = (el, ratio) => {
                const size = parseFloat(getComputedStyle(el).fontSize);
                const originalSize = baseFontSizes.get(el) || size;
                const floor = minSize(el);
                if (!Number.isFinite(size) || size <= floor + 0.1) return false;
                // Dense slides may shrink to the explicit readable minimum; layout spacing
                // is compressed separately by fit-dense rather than shrinking below it.
                const factor = Math.max(0.42, Math.min(0.98, ratio * 0.97));
                const nextSize = Math.max(floor, size * factor);
                if (nextSize >= size - 0.1) return false;
                el.style.setProperty("font-size", `${nextSize.toFixed(1)}px`, "important");
                return true;
              };
              let fitAttempts = 0;
              for (let attempt = 0; attempt < 16 && overflows(); attempt++) {
                fitAttempts = attempt + 1;
                if (attempt === 0) stage.classList.add("fit-compact");
                if (attempt === 2) stage.classList.add("fit-dense");
                let changed = false;
                const targetsNow = visibleTargets();
                // Shrink only the paragraph/title that clips its own text box.
                for (const el of targetsNow) {
                  if (hasClippedScrollContent(el) || hasTextBoxOverflow(el)) {
                    const ratios = [];
                    if (hasVerticalTextOverflow(el)) {
                      ratios.push((el.clientHeight - 1) / Math.max(el.scrollHeight + 1, 1));
                    }
                    if (hasHorizontalTextOverflow(el)) {
                      const text = el.querySelector(":scope > span");
                      const measuredWidth = text ? text.scrollWidth : el.scrollWidth;
                      const availableWidth = text ? text.clientWidth : el.clientWidth;
                      ratios.push((availableWidth - 1) / Math.max(measuredWidth + 1, 1));
                    }
                    changed = shrinkByRatio(el, Math.min(...ratios)) || changed;
                  }
                }
                // A parent content box can clip its children even when every text
                // block is individually inside the safe edge (e.g. split-panel
                // composition with height:100% and overflow:hidden). Fit the whole
                // stack to the container's measured scroll height first.
                const contentRect = content.getBoundingClientRect();
                const safeEdge = safeBottom();
                const contentHasInternalOverflow = hasClippedScrollContent(content);
                // A parent can clip horizontally even when vertical scroll metrics
                // match, especially with long CJK headlines inside a side-panel grid.
                if (contentHasInternalOverflow && content.scrollHeight > content.clientHeight + 2) {
                  const contentFitRatio = (content.clientHeight - 2) / Math.max(content.scrollHeight, 1);
                  for (const el of targetsNow) {
                    changed = shrinkByRatio(el, contentFitRatio) || changed;
                  }
                }
                if (content.scrollWidth > content.clientWidth + 2) {
                  const contentWidthFitRatio = (content.clientWidth - 2) / Math.max(content.scrollWidth, 1);
                  for (const el of targetsNow) {
                    changed = shrinkByRatio(el, contentWidthFitRatio) || changed;
                  }
                }
                if (contentRect.bottom > safeEdge + geometryTolerance) {
                  const ratio = (safeEdge - contentRect.top) / Math.max(contentRect.bottom - contentRect.top, 1);
                  for (const el of targetsNow) changed = shrinkByRatio(el, ratio) || changed;
                } else {
                  for (const el of targetsNow) {
                    const rect = el.getBoundingClientRect();
                    if (rect.bottom > safeEdge + geometryTolerance) {
                      const ratio = (safeEdge - rect.top) / Math.max(rect.height, 1);
                      changed = shrinkByRatio(el, ratio) || changed;
                    }
                  }
                }
                // Reach the dense-spacing pass before giving up. Parent-level overflow
                // may not belong to one text node, so the compact pass can make no change.
                if (!changed && attempt >= 2) break;
              }
              const safeEdge = safeBottom();
              const contentHorizontalOverflow = content.scrollWidth > content.clientWidth + 2;
              const contentVerticalOverflow = content.scrollHeight > content.clientHeight + 2;
              const containerOverflowDetails = hasClippedScrollContent(content) ? [{
                selector: "content-container",
                text: contentHorizontalOverflow
                  ? "combined child content exceeds clipped container horizontally"
                  : "combined child content exceeds clipped container vertically",
                bottom: +content.getBoundingClientRect().bottom.toFixed(1),
                safeBottom: +safeEdge.toFixed(1),
                scrollWidth: content.scrollWidth,
                clientWidth: content.clientWidth,
                scrollHeight: content.scrollHeight,
                clientHeight: content.clientHeight,
                overflowAxis: contentHorizontalOverflow && contentVerticalOverflow
                  ? "both" : contentHorizontalOverflow ? "horizontal" : "vertical",
                clipped: true
              }] : [];
              const overflowDetails = visibleTargets().map(el => {
                const rect = el.getBoundingClientRect();
                return {
                  selector: el.className && String(el.className) || el.tagName.toLowerCase(),
                  text: (el.innerText || el.textContent || "").replace(/\\s+/g, " ").slice(0, 120),
                  bottom: +rect.bottom.toFixed(1),
                  safeBottom: +safeEdge.toFixed(1),
                  scrollWidth: el.scrollWidth,
                  clientWidth: el.clientWidth,
                  scrollHeight: el.scrollHeight,
                  clientHeight: el.clientHeight,
                  overflowAxis: hasHorizontalTextOverflow(el) && hasVerticalTextOverflow(el)
                    ? "both" : hasHorizontalTextOverflow(el) ? "horizontal"
                    : hasVerticalTextOverflow(el) ? "vertical" : "geometry",
                  textChild: (() => {
                    const child = el.querySelector(":scope > span");
                    if (!child) return null;
                    const style = getComputedStyle(child);
                    return {
                      scrollWidth: child.scrollWidth,
                      clientWidth: child.clientWidth,
                      width: +child.getBoundingClientRect().width.toFixed(1),
                      whiteSpace: style.whiteSpace,
                      wordBreak: style.wordBreak,
                      overflowWrap: style.overflowWrap,
                      fontSize: style.fontSize,
                      minWidth: style.minWidth,
                      maxWidth: style.maxWidth
                    };
                  })(),
                  clipped: hasTextBoxOverflow(el) || hasClippedScrollContent(el) ||
                    rect.bottom > safeEdge + geometryTolerance
                };
              }).filter(item => item.clipped);
              const frameRect = stage.getBoundingClientRect();
              const textElements = visibleTargets().map(el => {
                const style = getComputedStyle(el);
                const bounds = el.getBoundingClientRect();
                const className = String(el.className || "").toString();
                const role = el.matches(".big") ? "title" :
                  /metric-label|chart-label|eyebrow|caption|badge/i.test(className) ? "label" : "body";
                const fontSize = parseFloat(style.fontSize) || 0;
                const minimum = role === "title" ? Math.max(28, innerHeight * 0.03) :
                  role === "label" ? Math.max(16, innerHeight * 0.014) :
                  Math.max(22, innerHeight * 0.022);
                return {
                  role, class_name: className,
                  text: (el.innerText || el.textContent || "").replace(/\\s+/g, " ").trim().slice(0, 180),
                  font_size_px: +fontSize.toFixed(1),
                  line_height: style.lineHeight,
                  font_weight: style.fontWeight,
                  recommended_min_font_size_px: +minimum.toFixed(1),
                  readability_status: fontSize >= minimum ? "readable_by_size" : "small_for_role",
                  bounds: {
                    left: +bounds.left.toFixed(1), top: +bounds.top.toFixed(1),
                    width: +bounds.width.toFixed(1), height: +bounds.height.toFixed(1)
                  }
                };
              });
              const occupied = textElements.filter(item => item.bounds.width > 0 && item.bounds.height > 0);
              const occupiedBounds = occupied.length ? {
                left: Math.min(...occupied.map(item => item.bounds.left)),
                top: Math.min(...occupied.map(item => item.bounds.top)),
                right: Math.max(...occupied.map(item => item.bounds.left + item.bounds.width)),
                bottom: Math.max(...occupied.map(item => item.bounds.top + item.bounds.height))
              } : null;
              const frameArea = frameRect.width * frameRect.height;
              const occupiedArea = occupiedBounds
                ? Math.max(0, occupiedBounds.right - occupiedBounds.left) *
                  Math.max(0, occupiedBounds.bottom - occupiedBounds.top) : 0;
              const topic = String(topicReference || "").toLocaleLowerCase();
              const slideCopy = visibleTargets().map(el => el.innerText || el.textContent || "")
                .join(" ").toLocaleLowerCase();
              const cjkBigrams = value => {
                const chars = Array.from(String(value || "").replace(/[^\\u3400-\\u9fff]/g, ""));
                return [...new Set(chars.slice(0, -1).map((ch, index) =>
                  ch + chars[index + 1]).filter(value => value.length === 2))];
              };
              const topicTerms = cjkBigrams(topic);
              const matchedTopicTerms = topicTerms.filter(term => slideCopy.includes(term));
              const topicOverlap = topicTerms.length
                ? matchedTopicTerms.length / topicTerms.length : null;
              // Record whether the real scene is actually carrying the frame or
              // has been reduced to a decorative tile behind an opaque card.
              const sceneMedia = stage.querySelector(
                ".broll, .visual-panel__media img, .visual-panel__media video"
              );
              const sceneMediaRect = sceneMedia ? sceneMedia.getBoundingClientRect() : null;
              const sceneMediaCoverage = sceneMediaRect && frameRect.width && frameRect.height
                ? Math.min(1, (sceneMediaRect.width * sceneMediaRect.height) /
                    (frameRect.width * frameRect.height)) : 0;
              const contentStyle = getComputedStyle(content);
              const rgba = contentStyle.backgroundColor.match(
                /rgba?\([^,]+,[^,]+,[^,]+,\s*([0-9.]+)\s*\)/
              );
              const contentBackgroundAlpha = rgba
                ? Number(rgba[1]) : (contentStyle.backgroundColor === "transparent" ? 0 : 1);
              const isFullBleed = !!sceneMediaRect &&
                sceneMediaRect.width >= frameRect.width * 0.92 &&
                sceneMediaRect.height >= frameRect.height * 0.92;
              return {
                passed: !overflows(),
                content: {
                  scrollWidth: content.scrollWidth, clientWidth: content.clientWidth,
                  scrollHeight: content.scrollHeight, clientHeight: content.clientHeight
                },
                safeBottom: +safeEdge.toFixed(1), geometryTolerance, attempts: fitAttempts,
                visibleTargets: visibleTargets().length,
                overflowDetails: [...containerOverflowDetails, ...overflowDetails],
                typography: {
                  text_elements: textElements,
                  text_element_count: textElements.length,
                  visible_text_element_count: occupied.length,
                  small_text_count: textElements.filter(item => item.readability_status === "small_for_role").length,
                  minimum_body_font_size_px: +Math.max(22, innerHeight * 0.022).toFixed(1),
                  minimum_title_font_size_px: +Math.max(28, innerHeight * 0.03).toFixed(1)
                },
                occupancy: {
                  content_bounds: {
                    left: +content.getBoundingClientRect().left.toFixed(1),
                    top: +content.getBoundingClientRect().top.toFixed(1),
                    width: +content.getBoundingClientRect().width.toFixed(1),
                    height: +content.getBoundingClientRect().height.toFixed(1)
                  },
                  text_occupied_bbox_ratio: frameArea
                    ? +Math.min(1, occupiedArea / frameArea).toFixed(4) : null,
                  combined_coverage_estimate: frameArea
                    ? +Math.min(1, occupiedArea / frameArea).toFixed(4) : null,
                  whitespace_note: "文字外框覆蓋率僅供排版檢視；刻意留白不會自動判定為缺陷。"
                },
                visual_scene: {
                  media_present: !!sceneMedia,
                  media_tag: sceneMedia ? sceneMedia.tagName.toLowerCase() : "none",
                  full_bleed: isFullBleed,
                  media_coverage_ratio: +sceneMediaCoverage.toFixed(4),
                  content_background_alpha: +contentBackgroundAlpha.toFixed(3),
                  opaque_card_surface: contentBackgroundAlpha >= 0.25,
                  video_looping: !!(sceneMedia && sceneMedia.tagName === "VIDEO" && sceneMedia.loop),
                  status: !sceneMedia ? "native_motion_or_chart" :
                    isFullBleed ? "cinematic_full_bleed" : "split_or_panel",
                },
                topic_alignment: {
                  topic_reference: topicReference || "",
                  method: "CJK bigram overlap heuristic; review signal only",
                  matched_terms: matchedTopicTerms,
                  topic_terms_checked: topicTerms.length,
                  overlap_estimate: topicOverlap,
                  status: topicOverlap === null ? "not_computable" :
                    topicOverlap >= 0.15 ? "some_topic_overlap" : "review_topic_relevance"
                }
              };
            }""", str(coin_context or ""))
            print("[STORY_SLIDE_LAYOUT_AUDIT] " + _serialize_layout_audit(layout_audit))
            if audit_path:
                # Record the composition the renderer actually selected, not merely
                # the upstream hint. The old audit read slide["layout"] directly,
                # which could say "quote" even when _slide_html rendered evidence,
                # comparison, timeline, process or data layouts.
                requested_layout = str(
                    slide.get("layout") or slide.get("layout_type")
                    or slide.get("role") or "storyboard"
                )
                effective_layout = resolve_story_layout_variant(slide)
                audit_record = dict(layout_audit)
                audit_record.update({
                    "slide": int(idx),
                    "passed": bool(layout_audit.get("passed")),
                    "audit_source": "shared_story_capture",
                    "slide_metadata": {
                        "effective_layout": effective_layout,
                        "requested_layout": requested_layout,
                        "visual_type": str(slide.get("visual_type") or "native"),
                        "composition": str(slide.get("composition") or "none"),
                        "title": str(slide.get("title") or slide.get("big") or ""),
                        "body": " ".join(str(value) for value in (slide.get("lines") or [])),
                        "narration_text": " ".join(
                            str(group.get("text") or "") if isinstance(group, dict)
                            else str(group[1]) if isinstance(group, (tuple, list)) and len(group) > 1
                            else ""
                            for group in (slide.get("dialogue") or [])
                        ),
                        "topic_title": str(coin_context or ""),
                        "highlights": slide.get("lines") or [],
                    },
                })
                with open(audit_path, "a", encoding="utf-8") as audit_file:
                    audit_file.write(json.dumps(audit_record, ensure_ascii=False) + "\n")
                print("[SLIDE_LAYOUT_AUDIT] " + _serialize_layout_audit(audit_record))
            if not layout_audit.get("passed"):
                raise RuntimeError(
                    f"[Minimal] 第 {idx + 1} 頁簡報內容超出下方 20% 安全區：{layout_audit}"
                )
            broll_started_at = time.monotonic()
            broll_ready = False
            if broll_path:
                try:
                    # Full-bleed clips and side-panel clips use different DOM containers.
                    # Image assets are rendered as <img> and do not need video decoding.
                    has_video = page.evaluate(
                        "() => !!document.querySelector('video.broll, .visual-panel__media video')"
                    )
                    has_image = page.evaluate(
                        "() => !!document.querySelector('img.broll, .visual-panel__media img')"
                    )
                    if has_video:
                        broll_state = _wait_for_broll_video(page)
                        print(
                            f"[Minimal] B-Roll 解碼並開始播放：{os.path.basename(broll_path)} "
                            f"({broll_state.get('width')}x{broll_state.get('height')}, "
                            f"{broll_state.get('duration')}s)"
                        )
                    elif has_image:
                        broll_state = _wait_for_broll_image(page)
                        print(
                            f"[Minimal] 已解碼 Pixabay 動態照片素材：{os.path.basename(broll_path)} "
                            f"({broll_state.get('width')}x{broll_state.get('height')})"
                        )
                    else:
                        raise RuntimeError("B-roll visual element is missing from the slide DOM")
                    broll_ready = True
                except Exception as broll_error:
                    # Capture the failing element state before removing its media layer.
                    broll_state = _broll_video_state(page)
                    page.evaluate("""() => {
                      const video = document.querySelector('video.broll, .visual-panel__media video');
                      if (video) { try { video.pause(); } catch (_) {} }
                      const panel = video && video.closest('.visual-panel');
                      if (panel) panel.remove();
                      else if (video) video.remove();
                      const image = document.querySelector('img.broll, .visual-panel__media img');
                      if (image) {
                        const imagePanel = image.closest('.visual-panel');
                        if (imagePanel) imagePanel.remove();
                        else image.remove();
                      }
                      const stage = document.querySelector('.stage');
                      if (stage) {
                        stage.classList.remove('has-broll');
                        stage.style.background = 'radial-gradient(circle at 18% 22%, rgba(30,64,110,.72), transparent 42%), radial-gradient(circle at 82% 78%, rgba(76,29,92,.55), transparent 44%), #071426';
                      }
                    }""")
                    print(
                        f"[Minimal] B-Roll 無法載入，改用內建動態簡報背景繼續製片："
                        f"{type(broll_error).__name__}: {broll_error}；"
                        f"video_state={json.dumps(broll_state, ensure_ascii=False)}"
                    )
            record_stage(
                "story_slide_broll_decode",
                time.monotonic() - broll_started_at,
                slide=idx,
                present=bool(broll_path),
                outcome="passed" if (not broll_path or broll_ready) else "fallback",
            )
            page.evaluate("(speed) => { window.__slideTimeScale = speed; document.getAnimations().forEach(animation => { try { animation.playbackRate = speed; } catch (_) {} }); document.querySelectorAll('video').forEach(video => { try { video.playbackRate = speed; } catch (_) {} }); }", capture_speed)
            motion_started_at = time.monotonic()
            page.evaluate("() => window.startRevealTimeline && window.startRevealTimeline()")
            page.wait_for_timeout(max(1, round(record_seconds * 1000 / capture_speed)))
            record_stage("story_slide_motion_capture", time.monotonic() - motion_started_at, slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed)
        except Exception as error:
            render_error = error
        finally:
            # Chromium 偶發自行關閉 page/context 時，close() 會拋出
            # TargetClosedError；共用錄影器保留原始渲染錯誤並回報清理狀態。
            recording_path = capture.close(suppress_errors=True)
            if capture.close_error:
                print(
                    f"[Minimal] Playwright Context 關閉時已有錯誤："
                    f"{type(capture.close_error).__name__}: {capture.close_error}"
                )
        if render_error is not None:
            raise RuntimeError(
                f"[Minimal] 第 {idx + 1} 頁瀏覽器錄影失敗："
                f"{type(render_error).__name__}: {render_error}"
            ) from render_error
        if capture.path_error:
            raise RuntimeError(
                f"[Minimal] 第 {idx + 1} 頁錄影檔無法完成："
                f"{type(capture.path_error).__name__}: {capture.path_error}"
            ) from capture.path_error
        if not os.path.isfile(recording_path) or os.path.getsize(recording_path) <= 0:
            raise RuntimeError(
                f"[Minimal] 第 {idx + 1} 頁錄影檔不存在或為空：{recording_path}"
            )
        recording_duration = _probe_recording_duration(recording_path)
        capture_offset = _capture_offset_from_recording_duration(
            recording_duration, record_seconds, capture_speed
        )
        record_stage(
            "story_slide_browser_capture",
            time.monotonic() - recording_started_at,
            slide=idx,
            target_seconds=round(float(dur_sec), 3),
            capture_speed=capture_speed,
            recording_seconds=round(recording_duration, 4),
            capture_offset=round(capture_offset, 4),
        )
        filters = _build_story_capture_filter(
            capture_offset, record_seconds, capture_speed, dur_sec,
            frame_count=target_frame_count,
        )
        encode_started_at = time.monotonic()
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", recording_path,
                    "-vf", filters, "-frames:v", str(target_frame_count),
                    "-an", "-r", str(FPS), "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", media_engine.VIDEO_CRF,
                    "-pix_fmt", "yuv420p", out_mp4,
                ],
                check=True,
            )
        except Exception:
            record_stage("story_slide_ffmpeg_encode", time.monotonic() - encode_started_at, slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed, outcome="failed", preset="veryfast")
            raise
        encoded_duration = _probe_recording_duration(out_mp4)
        actual_frame_count = _probe_video_frame_count(out_mp4)
        expected_segment_duration = target_frame_count / float(FPS)
        frame_correction = target_frame_count - actual_frame_count
        if frame_correction < 0 or frame_correction > 3:
            record_stage(
                "story_slide_ffmpeg_encode",
                time.monotonic() - encode_started_at,
                slide=idx,
                target_seconds=round(float(dur_sec), 3),
                encoded_seconds=round(encoded_duration, 4),
                target_frames=target_frame_count,
                actual_frames=actual_frame_count,
                frame_correction=frame_correction,
                capture_speed=capture_speed,
                outcome="duration_mismatch",
                preset="veryfast",
            )
            raise RuntimeError(
                f"[Minimal] 第 {idx + 1} 頁影格數差距過大："
                f"target={target_frame_count}, actual={actual_frame_count}, "
                "只允許逐頁補足最多 3 個缺少影格，不接受超額影格。"
            )
        record_stage(
            "story_slide_ffmpeg_encode",
            time.monotonic() - encode_started_at,
            slide=idx,
            target_seconds=round(float(dur_sec), 3),
            encoded_seconds=round(encoded_duration, 4),
            target_frames=target_frame_count,
            actual_frames=actual_frame_count,
            frame_correction=frame_correction,
            expected_segment_duration=round(expected_segment_duration, 4),
            capture_speed=capture_speed,
            outcome="passed",
            preset="veryfast",
        )
    record_stage("story_slide_total", time.monotonic() - total_started_at, slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed)
    return out_mp4


# ── 逐頁 TTS 合成（雙軌發音） ────────────────────────────
