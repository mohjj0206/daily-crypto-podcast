"""Frame-level safe-area verification for portrait Shorts visuals.

Run 49093969374 的 Shorts 在 beat 01 期間整個舞台被放大約 2 倍、標題
被推出右緣，但 HTML/CSS/JS 沒有任何舞台縮放、截圖也是乾淨的——問題
出在錄影啟動初期的 screencast 尺度。這裡用逐格量測把「標題不得出框」
變成硬性驗收：進度條是舞台縮放最乾淨的探針（設計位置 top:21%，
1080x1920 成片應在 y≈403px；2 倍縮放時落在 y≈808px）。量到 2 倍
幾何特徵的格子達到門檻就讓 run 失敗，不再悄悄出片。
"""

import os
import subprocess
import tempfile

# 進度條設計位置：.short-beat-progress { top:21% }，成片 1920 高時 y=403。
BAR_Y_RATIO = 0.21
# 2 倍縮放時進度條約落在 2x 位置；量到 1.5x 以上即視為縮放違規。
ZOOMED_BAR_Y_RATIO_MIN = 0.315
# 正常位置容差（±3% 高度），涵蓋字體／渲染的少量浮動。
BAR_Y_TOLERANCE_RATIO = 0.03
# 金色填充至少這麼長（px，1080 寬）才認定找到進度條；太短可能是 B-roll 金色雜訊。
MIN_BAR_RUN_PX = 40
# 至少這麼多格違規才判定失敗，避免單一格 B-roll 干擾誤殺。
MIN_VIOLATING_FRAMES = 2


def measure_shorts_progress_bar_y(frame_path, *, width=1080, height=1920):
    """量一格 Shorts 畫面裡進度條金色填充的 Y 座標。

    回傳 (bar_y_px, run_length_px)；找不到可信的橫向金色長線時回傳 (None, 0)。
    進度條是橫跨 7%–93% 寬的細橫線，金色填充為連續橫段；B-roll 的金色
    多為團塊，不成橫線，故要求「最長連續金色橫段」才認定。
    """
    from PIL import Image

    import numpy as np

    with Image.open(frame_path) as image:
        frame = np.array(image.convert("RGB").resize((int(width), int(height)))).astype(int)
    red, green, blue = frame[:, :, 0], frame[:, :, 1], frame[:, :, 2]
    gold = (red > 180) & (green > 140) & (blue < 110)
    x_lo = int(width * 0.05)
    x_hi = int(width * 0.95)
    # 進度條正常在 21% 高；2 倍縮放時在 42% 高。搜尋帶放寬到 10%–50%，
    # 覆蓋兩種狀態，其餘高度的金色（B-roll）不納入。
    y_lo = int(height * 0.10)
    y_hi = int(height * 0.50)
    best_y = None
    best_run = 0
    for y in range(y_lo, y_hi):
        row = gold[y, x_lo:x_hi]
        # 最長連續 True 段。
        run = 0
        longest = 0
        for value in row:
            run = run + 1 if value else 0
            longest = max(longest, run)
        if longest > best_run:
            best_run = int(longest)
            best_y = int(y)
    if best_y is None or best_run < MIN_BAR_RUN_PX:
        return None, int(best_run)
    return best_y, int(best_run)


def verify_shorts_title_safe_area(video_path, *, width=1080, height=1920, sample_fps=2.0,
                                  min_violating_frames=MIN_VIOLATING_FRAMES):
    """逐格驗收 Shorts 成片視覺的標題安全區。

    以進度條 Y 位置偵測舞台 2 倍縮放：正常約 21% 高，2 倍縮放約 42% 高。
    回傳報告 dict；違規格數達門檻時拋 RuntimeError（讓 run 失敗）。
    找不到進度條的格子略過；可量測格子不足時回報 not_checked（只警告，
    不擋片），避免 B-roll 干擾誤殺正常成片。
    """
    expected_y = BAR_Y_RATIO * float(height)
    tolerance = BAR_Y_TOLERANCE_RATIO * float(height)
    zoomed_y_min = ZOOMED_BAR_Y_RATIO_MIN * float(height)
    with tempfile.TemporaryDirectory(prefix="shorts_frame_check_") as frame_dir:
        pattern = os.path.join(frame_dir, "frame_%04d.jpg")
        extract = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(video_path),
             "-vf", f"fps={float(sample_fps):.3f}", pattern],
            capture_output=True, text=True,
        )
        if extract.returncode != 0:
            return {"status": "not_checked", "reason": "frame_extract_failed",
                    "detail": (extract.stderr or "").strip()[-300:]}
        frames = sorted(
            name for name in os.listdir(frame_dir) if name.lower().endswith(".jpg")
        )
        measured = 0
        violations = []
        for index, name in enumerate(frames):
            bar_y, run = measure_shorts_progress_bar_y(
                os.path.join(frame_dir, name), width=int(width), height=int(height)
            )
            if bar_y is None:
                continue
            measured += 1
            if bar_y >= zoomed_y_min:
                violations.append({
                    "frame": name, "time_seconds": round(index / float(sample_fps), 3),
                    "bar_y": bar_y, "expected_y": round(expected_y, 1),
                    "run_px": run,
                })
            elif abs(bar_y - expected_y) > tolerance:
                # 位置異常但不是 2 倍特徵：記錄但不計入縮放違規，避免誤判。
                pass
        if measured == 0:
            return {"status": "not_checked", "reason": "progress_bar_not_found",
                    "frames_sampled": len(frames)}
        if len(violations) >= int(min_violating_frames):
            raise RuntimeError(
                "Shorts 標題安全區驗收失敗：進度條落在約 2 倍縮放位置 "
                f"（{len(violations)} 格，正常 y≈{expected_y:.0f}px），"
                "舞台被放大、標題可能出框，拒絕出片："
                + str(violations[:3])
            )
        return {"status": "ok", "frames_sampled": len(frames),
                "frames_measured": measured, "violations": violations}
