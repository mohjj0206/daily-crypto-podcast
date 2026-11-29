"""教學卡片 Playwright 錄製與 FFmpeg 輸出。"""

import subprocess
import tempfile


def record_tutorial_card(browser, index, card, duration, chart_markup, broll_path, card_html, main_video_width, main_video_height, video_fps, video_crf):
    # 必須錄完整卡片時長，否則 B-roll 只播放前 4 秒，後面會凍結成靜態畫面。
    record_seconds = max(0.1, float(duration))
    tpad = ""
    with tempfile.TemporaryDirectory(prefix=f"tcard_{index}_") as record_dir:
        context = browser.new_context(
            viewport={"width": main_video_width, "height": main_video_height},
            record_video_dir=record_dir,
            record_video_size={"width": main_video_width, "height": main_video_height},
        )
        page = context.new_page()
        video = page.video
        try:
            page.set_content(card_html(card, chart_markup, broll_path, duration), wait_until="load")
            if broll_path:
                page.wait_for_function(
                    "() => { const v = document.querySelector('video'); "
                    "return !!v && v.readyState >= 2 && v.videoWidth > 0 && v.videoHeight > 0; }",
                    timeout=20000,
                )
                page.evaluate("() => { const v = document.querySelector('video'); if (v) v.play(); }")
            page.wait_for_timeout(max(1, round(record_seconds * 1000)))
        finally:
            context.close()
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", video.path(),
                "-vf", (
                    f"fps={video_fps},scale={main_video_width}:{main_video_height}:flags=lanczos,"
                    f"trim=duration={record_seconds:.6f},setpts=PTS-STARTPTS{tpad},format=yuv420p"
                ),
                "-t", f"{duration:.6f}", "-an", "-r", str(video_fps),
                "-c:v", "libx264", "-preset", "medium", "-crf", video_crf,
                "-pix_fmt", "yuv420p", f"tutorial_p{index}.mp4",
            ],
            check=True,
        )
