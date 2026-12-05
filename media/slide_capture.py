"""Playwright capture and FFmpeg assembly for animated presentation slides."""

import json
import os
import subprocess
import time

from media.production_telemetry import record_stage
from media.browser_capture import BrowserVideoCapture


def _capture_speed():
    """Return a conservative time-compression factor for browser slide recording."""
    try:
        value = float(os.environ.get("SLIDE_CAPTURE_SPEED", "2.0"))
    except (TypeError, ValueError):
        value = 2.0
    return max(1.0, min(2.0, value))


def capture_slide_video(
    *,
    idx,
    slide_data,
    html_doc,
    browser,
    dur_sec,
    out_mp4,
    main_video_width,
    main_video_height,
    video_fps,
    video_crf,
    capture_preroll,
    tail_record_seconds,
):
    """Record the rendered slide and assemble its poster plus animated tail."""
    total_started_at = time.monotonic()
    capture_speed = _capture_speed()
    with BrowserVideoCapture(
        browser,
        viewport={"width": main_video_width, "height": main_video_height},
        record_video_size={"width": main_video_width, "height": main_video_height},
        device_scale_factor=2,
        prefix=f"slide_{idx}_",
    ) as capture:
        record_dir = capture.record_dir
        page = capture.page
        recording_started_at = time.monotonic()
        video = capture.video
        try:
            setup_started_at = time.monotonic()
            page.set_content(html_doc, wait_until="load")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            record_stage("slide_browser_setup", time.monotonic() - setup_started_at, slide=idx)
            # 不只確認檔案存在：必須確認 Chromium 真正解碼並播放 Pixabay 影片，
            # 否則禁止把「已下載」誤當成「已顯示」。
            broll_started_at = time.monotonic()
            if slide_data.get("broll_path"):
                try:
                    page.wait_for_function(
                        "() => { const v = document.querySelector('.broll-bg'); "
                        "return !!v && v.readyState >= 2 && v.videoWidth > 0 && v.videoHeight > 0; }",
                        timeout=8000,
                    )
                    page.evaluate(
                        "() => { const v = document.querySelector('.broll-bg'); "
                        "if (v) { v.muted = true; v.play().catch(() => false); } }"
                    )
                    page.wait_for_function(
                        "() => { const v = document.querySelector('.broll-bg'); "
                        "return !!v && v.currentTime > 0.15; }",
                        timeout=8000,
                    )
                    print(
                        f"[Pixabay B-Roll] 第 {idx} 頁已確認影片解碼播放："
                        f"{os.path.basename(slide_data['broll_path'])}"
                    )
                except Exception as broll_error:
                    # A browser codec/autoplay failure is an optional visual-asset failure,
                    # not a reason to discard the complete narrated episode.
                    page.evaluate("""() => {
                      const video = document.querySelector('.broll-bg');
                      if (video) { video.pause(); video.remove(); }
                      const veil = document.querySelector('.broll-veil');
                      if (veil) veil.remove();
                      document.querySelectorAll('.slide-stage.has-broll').forEach(stage => {
                        stage.classList.remove('has-broll');
                        stage.style.background = '#070b14';
                      });
                    }""")
                    print(
                        f"::warning::第 {idx} 頁 Pixabay 影片無法在 Chromium 解碼播放，"
                        f"本頁改用簡報背景繼續渲染：{type(broll_error).__name__}: {broll_error}"
                    )
            record_stage("slide_broll_decode", time.monotonic() - broll_started_at, slide=idx, present=bool(slide_data.get("broll_path")))
            layout_started_at = time.monotonic()
            # Prepare only the first spoken point before measuring layout. Hidden future
            # points must not force the title/body to shrink or scale the whole frame.
            page.evaluate("() => window.prepareSlideLayout && window.prepareSlideLayout()")
            # Reveal activation changes display/layout synchronously, but Chromium may
            # not have completed style/layout and font metric propagation yet. Wait for
            # two paint frames before measuring; this avoids treating a transient frame
            # as a real clipping failure while keeping the strict overflow gate intact.
            page.evaluate("""() => new Promise(resolve => {
              requestAnimationFrame(() => requestAnimationFrame(resolve));
            })""")
            # Pin the narration panel and active content to the true viewport center.
            page.evaluate("""() => {
              const frame = document.querySelector('.frame');
              if (frame) {
                frame.style.setProperty('left', '5%', 'important');
                frame.style.setProperty('right', '5%', 'important');
                frame.style.setProperty('width', '90%', 'important');
                frame.style.setProperty('top', '2%', 'important');
                frame.style.setProperty('height', '80%', 'important');
                frame.style.setProperty('max-height', '80%', 'important');
                frame.style.setProperty('bottom', 'auto', 'important');
              }
              document.querySelectorAll('.reveal-node.is-active').forEach(node => {
                node.style.setProperty('margin-left', 'auto', 'important');
                node.style.setProperty('margin-right', 'auto', 'important');
              });
            }""")
            layout_ok = page.evaluate("() => window.fitSlideLayout()")
            layout_audit = page.evaluate("""(fitLayoutResult) => {
              const rect = el => {
                if (!el) return null;
                const r = el.getBoundingClientRect();
                return {left:+r.left.toFixed(1), right:+r.right.toFixed(1),
                  top:+r.top.toFixed(1), bottom:+r.bottom.toFixed(1),
                  width:+r.width.toFixed(1), height:+r.height.toFixed(1),
                  scrollWidth:el.scrollWidth, clientWidth:el.clientWidth,
                  scrollHeight:el.scrollHeight, clientHeight:el.clientHeight};
              };
              const frame = document.querySelector('.frame');
              const title = document.querySelector('.frame h1');
              const content = document.querySelector('.content');
              const hasRenderableContent = el => {
                const text = (el.innerText || el.textContent || '').replace(/\s+/g, '').trim();
                return text.length > 0 || !!el.querySelector('img, svg, canvas, video');
              };
              const isVisibleContent = el => {
                if (!el.getClientRects().length || !hasRenderableContent(el)) return false;
                const r = el.getBoundingClientRect();
                const style = getComputedStyle(el);
                return r.width > 1 && r.height > 1 &&
                  style.display !== 'none' && style.visibility !== 'hidden' &&
                  parseFloat(style.opacity || '1') > 0.01;
              };
              const active = [...document.querySelectorAll(
                '.reveal-node, .frame li, .impact-quote-text, .impact-sub, .step-text, .versus-body, .timeline-card, .spotlight-card, .metric-card'
              )].filter(isVisibleContent)
                .map(el => {
                  const r = el.getBoundingClientRect();
                  return {
                    tag:el.tagName.toLowerCase(),
                    class_name:String(el.className || '').toString(),
                    text:(el.innerText || el.textContent || '').replace(/\\s+/g, ' ').slice(0,240),
                    ...rect(el),
                    overflow_width:el.scrollWidth > el.clientWidth + 1,
                    overflow_height:el.scrollHeight > el.clientHeight + 1,
                    above_content:r.top < (content ? content.getBoundingClientRect().top - 1 : 0),
                    below_frame:r.bottom > (frame ? frame.getBoundingClientRect().bottom - 12 : innerHeight)
                  };
                });
              const frameRect = frame ? frame.getBoundingClientRect() : null;
              const centeredNodes = [...document.querySelectorAll('.reveal-node.is-active')]
                .filter(isVisibleContent)
                .map(el => {
                  const r = el.getBoundingClientRect();
                  return +Math.abs((r.left + r.right) / 2 - innerWidth / 2).toFixed(1);
                });
              const titleRect = title ? title.getBoundingClientRect() : null;
              const frameRectForAudit = frame ? frame.getBoundingClientRect() : null;
              const contentRectForAudit = content ? content.getBoundingClientRect() : null;
              const visualPanel = document.querySelector('.visual-panel');
              const visualPanelRect = visualPanel ? visualPanel.getBoundingClientRect() : null;
              const visualPanelSafeArea = !visualPanelRect || !frameRectForAudit || (
                visualPanelRect.left >= frameRectForAudit.left - 1 &&
                visualPanelRect.right <= frameRectForAudit.right + 1 &&
                visualPanelRect.top >= frameRectForAudit.top - 1 &&
                visualPanelRect.bottom <= frameRectForAudit.bottom - 12
              );
              // scrollHeight/clientHeight are integer-rounded; allow only a 4px
              // parent-container rounding tolerance. Individual text/card checks
              // below remain strict so actual clipped copy is never waved through.
              const contentRoundingTolerancePx = 4;
              const contentOverflowPx = content
                ? Math.max(0, content.scrollHeight - content.clientHeight) : 0;
              const overflowChecks = {
                title_width: !!title && title.scrollWidth > title.clientWidth + 1,
                title_height: !!title && title.scrollHeight > title.clientHeight + 1,
                title_below_frame: !!titleRect && !!frameRectForAudit && titleRect.bottom > frameRectForAudit.bottom - 12,
                content_height: contentOverflowPx > contentRoundingTolerancePx,
                frame_height: !!frame && frame.scrollHeight > frame.clientHeight + 1
              };
              return {viewport:{width:innerWidth,height:innerHeight},
                frame:rect(frame), title:rect(title), content:rect(content),
                visual_panel:rect(visualPanel), visual_panel_safe_area:visualPanelSafeArea,
                content_overflow_px:contentOverflowPx,
                fit_layout_result:fitLayoutResult,
                layout_failure:window.__slideLayoutFailure || null,
                overflow_checks:overflowChecks,
                frame_center_offset_px: frameRect ? +Math.abs((frameRect.left + frameRect.right) / 2 - innerWidth / 2).toFixed(1) : null,
                active_center_offsets_px:centeredNodes, active};
            }""", layout_ok)
            # Active reveal nodes may intentionally occupy one side of a split layout
            # (e.g. chart + explanation panel). Requiring every node's center to match
            # the viewport center rejects valid compositions by hundreds of pixels.
            # Only the outer slide frame must be centered; text clipping remains guarded
            # by fitSlideLayout() and the measured content/frame bounds.
            centered = (
                layout_audit.get("frame_center_offset_px") is not None
                and layout_audit["frame_center_offset_px"] <= 3
            )
            layout_audit.update({"slide": idx, "passed": bool(layout_ok and centered)})
            with open("daily_slide_layout_audit.jsonl", "a", encoding="utf-8") as audit_file:
                audit_file.write(json.dumps(layout_audit, ensure_ascii=False) + "\n")
            print("[SLIDE_LAYOUT_AUDIT] " + json.dumps(layout_audit, ensure_ascii=False))
            if not layout_audit["passed"]:
                raise RuntimeError(
                    f"Slide {idx} failed final layout verification; "
                    "refusing to render cropped slide text."
                )
            record_stage("slide_layout_prepare_and_audit", time.monotonic() - layout_started_at, slide=idx, passed=True)
            poster_started_at = time.monotonic()
            # Compress browser wall-clock time without changing the authored slide timeline.
            page.evaluate("(speed) => { window.__slideTimeScale = speed; }", capture_speed)
            page.evaluate("() => window.resetSlideRevealClock && window.resetSlideRevealClock()")
            page.wait_for_timeout(max(1, round(capture_preroll * 1000 / capture_speed)))
            capture_offset = time.monotonic() - recording_started_at
            poster_path = os.path.join(record_dir, "poster.png")
            page.screenshot(path=poster_path)
            record_stage("slide_poster_capture", time.monotonic() - poster_started_at, slide=idx, capture_speed=capture_speed)
            motion_started_at = time.monotonic()
            # Start motion at the first recorded tail frame, not during the poster preroll.
            page.evaluate("""(speed) => {
              document.getAnimations().forEach(animation => {
                try { animation.playbackRate = speed; } catch (_) {}
              });
              document.querySelectorAll("video").forEach(video => {
                try { video.playbackRate = speed; } catch (_) {}
              });
            }""", capture_speed)
            page.evaluate("() => window.startPresentationMotion && window.startPresentationMotion()")
            page.wait_for_timeout(max(1, round(tail_record_seconds * 1000 / capture_speed)))
            record_stage("slide_motion_capture", time.monotonic() - motion_started_at, slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed)
        finally:
            recording_path = capture.close()
        record_stage(
            "slide_browser_capture", time.monotonic() - recording_started_at,
            slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed,
        )
        tail_duration = max(0.1, float(dur_sec) - capture_preroll)
        poster_filter = (
            f"[0:v]fps={video_fps},scale={main_video_width}:{main_video_height}:flags=lanczos,"
            f"trim=duration={capture_preroll:.6f},setpts=PTS-STARTPTS,format=yuv420p[poster];"
            f"[1:v]trim=start={capture_offset:.6f},setpts={capture_speed:.6f}*(PTS-STARTPTS),fps={video_fps},"
            f"scale={main_video_width}:{main_video_height}:flags=lanczos,"
            f"tpad=stop_mode=clone:stop_duration={float(dur_sec):.6f},"
            f"trim=duration={tail_duration:.6f},format=yuv420p[tail];"
            "[poster][tail]concat=n=2:v=1:a=0[v]"
        )
        encode_started_at = time.monotonic()
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-loop", "1", "-framerate", str(video_fps),
                    "-t", f"{capture_preroll:.6f}", "-i", poster_path,
                    "-i", recording_path,
                    "-filter_complex", poster_filter, "-map", "[v]",
                    "-t", f"{dur_sec:.6f}", "-an", "-r", str(video_fps),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", video_crf,
                    "-pix_fmt", "yuv420p", out_mp4,
                ],
                check=True, timeout=max(600, int(float(dur_sec) * 3.0)),
            )
        except Exception:
            record_stage(
                "slide_ffmpeg_encode", time.monotonic() - encode_started_at,
                slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed,
                preset="veryfast", outcome="failed",
            )
            raise
        record_stage(
            "slide_ffmpeg_encode", time.monotonic() - encode_started_at,
            slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed,
            preset="veryfast", outcome="passed",
        )
        record_stage(
            "slide_total", time.monotonic() - total_started_at,
            slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed,
        )
