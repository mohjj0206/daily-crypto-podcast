"""Playwright capture and FFmpeg assembly for animated presentation slides."""

import os
import subprocess
import tempfile
import time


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
    with tempfile.TemporaryDirectory(prefix=f"slide_{idx}_") as record_dir:
        context = browser.new_context(
            viewport={"width": main_video_width, "height": main_video_height},
            device_scale_factor=2,
            record_video_dir=record_dir,
            record_video_size={"width": main_video_width, "height": main_video_height},
        )
        page = context.new_page()
        recording_started_at = time.monotonic()
        video = page.video
        try:
            page.set_content(html_doc, wait_until="load")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            # 不只確認檔案存在：必須確認 Chromium 真正解碼並播放 Pixabay 影片，
            # 否則禁止把「已下載」誤當成「已顯示」。
            if slide_data.get("broll_path"):
                page.wait_for_function(
                    "() => { const v = document.querySelector('.broll-bg'); "
                    "return !!v && v.readyState >= 2 && v.videoWidth > 0 && v.videoHeight > 0; }",
                    timeout=20000,
                )
                page.evaluate(
                    "() => { const v = document.querySelector('.broll-bg'); "
                    "if (v) { v.muted = true; v.play(); } }"
                )
                page.wait_for_function(
                    "() => { const v = document.querySelector('.broll-bg'); "
                    "return !!v && v.currentTime > 0.15; }",
                    timeout=10000,
                )
                print(
                    f"[Pixabay B-Roll] 第 {idx} 頁已確認影片解碼播放："
                    f"{os.path.basename(slide_data['broll_path'])}"
                )
            # Prepare only the first spoken point before measuring layout. Hidden future
            # points must not force the title/body to shrink or scale the whole frame.
            page.evaluate("() => window.prepareSlideLayout && window.prepareSlideLayout()")
            if not page.evaluate("() => window.fitSlideLayout()"):
                print(
                    f"Slide {idx} still overflows at the readability floor; "
                    "kept native size instead of shrinking the entire frame."
                )
            page.evaluate("() => window.resetSlideRevealClock && window.resetSlideRevealClock()")
            page.wait_for_timeout(max(1, round(capture_preroll * 1000)))
            capture_offset = time.monotonic() - recording_started_at
            poster_path = os.path.join(record_dir, "poster.png")
            page.screenshot(path=poster_path)
            page.wait_for_timeout(max(1, round(tail_record_seconds * 1000)))
        finally:
            context.close()
        recording_path = video.path()
        tail_duration = max(0.1, float(dur_sec) - capture_preroll)
        poster_filter = (
            f"[0:v]fps={video_fps},scale={main_video_width}:{main_video_height}:flags=lanczos,"
            f"trim=duration={capture_preroll:.6f},setpts=PTS-STARTPTS,format=yuv420p[poster];"
            f"[1:v]trim=start={capture_offset:.6f},setpts=PTS-STARTPTS,fps={video_fps},"
            f"scale={main_video_width}:{main_video_height}:flags=lanczos,"
            f"tpad=stop_mode=clone:stop_duration={float(dur_sec):.6f},"
            f"trim=duration={tail_duration:.6f},format=yuv420p[tail];"
            "[poster][tail]concat=n=2:v=1:a=0[v]"
        )
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-loop", "1", "-framerate", str(video_fps),
                "-t", f"{capture_preroll:.6f}", "-i", poster_path,
                "-i", recording_path,
                "-filter_complex", poster_filter, "-map", "[v]",
                "-t", f"{dur_sec:.6f}", "-an", "-r", str(video_fps),
                "-c:v", "libx264", "-preset", "medium", "-crf", video_crf,
                "-pix_fmt", "yuv420p", out_mp4,
            ],
            check=True,
        )
