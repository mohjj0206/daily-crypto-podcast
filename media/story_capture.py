"""Playwright and FFmpeg capture for Mini Story slide pages."""

import os
import subprocess
import tempfile

import media_engine
from media.story_slides import _slide_html


MAIN_W = media_engine.MAIN_VIDEO_WIDTH
MAIN_H = media_engine.MAIN_VIDEO_HEIGHT
FPS = media_engine.VIDEO_FPS


def render_slide_video(idx, slide, dur_sec, reveal_seconds, broll_path, browser, page_label, coin_context=''):
    html_doc = _slide_html(slide, reveal_seconds, broll_path, page_label, dur_sec, coin_context=coin_context)
    out_mp4 = f"story_p{idx}.mp4"
    record_seconds = dur_sec + 0.6
    tpad = ",tpad=stop_mode=clone:stop_duration=1"
    with tempfile.TemporaryDirectory(prefix=f"story_slide_{idx}_") as record_dir:
        context = browser.new_context(
            viewport={"width": MAIN_W, "height": MAIN_H},
            device_scale_factor=1,
            record_video_dir=record_dir,
            record_video_size={"width": MAIN_W, "height": MAIN_H},
        )
        page = context.new_page()
        video = page.video
        render_error = None
        try:
            page.set_content(html_doc, wait_until="load")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            if broll_path:
                page.wait_for_function(
                    "() => { const v = document.querySelector('.broll'); "
                    "return !!v && v.readyState >= 2 && v.videoWidth > 0 && v.videoHeight > 0; }",
                    timeout=20000,
                )
                page.evaluate("() => document.querySelector('.broll').play()")
                page.wait_for_function(
                    "() => { const v = document.querySelector('.broll'); return v && v.currentTime > 0.15; }",
                    timeout=10000,
                )
                print(f"[Minimal] 已確認 Pixabay 影片正在播放：{os.path.basename(broll_path)}")
            page.evaluate("() => window.startRevealTimeline && window.startRevealTimeline()")
            page.wait_for_timeout(max(1, round(record_seconds * 1000)))
        except Exception as error:
            render_error = error
        finally:
            # Chromium 偶發自行關閉 page/context 時，close() 會拋出
            # TargetClosedError；不可讓清理例外覆蓋真正的錄影結果或原始錯誤。
            try:
                context.close()
            except Exception as close_error:
                print(
                    f"[Minimal] Playwright Context 已先行關閉，略過重複 close："
                    f"{type(close_error).__name__}: {close_error}"
                )
        if render_error is not None:
            raise RuntimeError(
                f"[Minimal] 第 {idx + 1} 頁瀏覽器錄影失敗："
                f"{type(render_error).__name__}: {render_error}"
            ) from render_error
        try:
            recording_path = video.path()
        except Exception as error:
            raise RuntimeError(
                f"[Minimal] 第 {idx + 1} 頁錄影檔無法完成："
                f"{type(error).__name__}: {error}"
            ) from error
        if not os.path.isfile(recording_path) or os.path.getsize(recording_path) <= 0:
            raise RuntimeError(
                f"[Minimal] 第 {idx + 1} 頁錄影檔不存在或為空：{recording_path}"
            )
        filters = (
            f"fps={FPS},scale={MAIN_W}:{MAIN_H}:flags=lanczos,"
            f"trim=duration={record_seconds:.6f},setpts=PTS-STARTPTS{tpad},format=yuv420p"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", recording_path,
                "-vf", filters, "-t", f"{dur_sec:.6f}",
                "-an", "-r", str(FPS), "-c:v", "libx264",
                "-preset", "medium", "-crf", media_engine.VIDEO_CRF,
                "-pix_fmt", "yuv420p", out_mp4,
            ],
            check=True,
        )
    return out_mp4


# ── 逐頁 TTS 合成（雙軌發音） ────────────────────────────
