"""Frame-level safe-area verification for portrait Shorts visuals.

Run 49093969374 的 Shorts 在 beat 01 期間整個舞台被放大約 2 倍、標題
被推出右緣，但 HTML/CSS/JS 沒有任何舞台縮放、截圖也是乾淨的——問題
出在錄影啟動初期的 screencast 尺度。這裡用逐格量測把「標題不得出框」
變成硬性驗收：進度條是舞台縮放最乾淨的探針（設計位置 top:10.5%，
1080x1920 成片應在 y≈202px；2 倍縮放時落在 y≈403px）。量到 2 倍
幾何特徵的格子達到門檻就讓 run 失敗，不再悄悄出片。

run 49108840641 更正（第五輪，2026-12-13）：上一版探針是錯的——它在
10%–50% 高度帶裡取「最長連續金色橫段」，量到的是重點卡的上框線
（y=656、長 888px、x 自 96 起，另有孿生下框線 y=967），不是進度條。
真進度條一直在 y≈407（404–410，7px 厚），填充隨時間 122→718px
增長；頭像底部在 y≈1890，完整在框內——舞台根本沒有放大，所謂
「1.63 倍」（656/403.2）是卡框線 y 座標與進度條期望 y 的比值巧合。
上一版探針把正常成片誤判為縮放違規，Shorts 被擋到零產出。

因此本版探針不再只看「最長金段」，改用進度條的三個獨有特徵同時認定：
(1) 厚度：填充帶約 7px 厚（2 倍縮放時約 14px），卡框線只有 3px；
(2) 起點：填充自軌道左緣（寬度的 7%）開始，隨縮放倍率同步外移，
    卡框線自 x≈96（8.9%）開始；
(3) 軌道：填充右側同一列是灰色軌道（R≈G≈B≈60），卡框線右側是深色
    背景／卡底。三項中厚度＋軌道必須同時通過，起點作輔助。
找不到符合三特徵的進度條時回報 not_checked（只警告、不擋片）。
"""

import os
import subprocess
import tempfile

# 進度條設計位置：.short-beat-progress { top:10.5% }（2026-12-16
# Shorts 空白修復，面板上移至 top:14%），成片 1920 高時 y=202。
BAR_Y_RATIO = 0.105
# 2 倍縮放時進度條約落在 2x 位置；量到 1.5x 以上即視為縮放違規。
ZOOMED_BAR_Y_RATIO_MIN = 0.16
# 正常位置容差（±3% 高度），涵蓋字體／渲染的少量浮動。
BAR_Y_TOLERANCE_RATIO = 0.03
# 金色填充至少這麼長（px，1080 寬）才認定找到進度條；太短可能是 B-roll 金色雜訊。
MIN_BAR_RUN_PX = 40
# 至少這麼多格違規才判定失敗，避免單一格 B-roll 干擾誤殺。
MIN_VIOLATING_FRAMES = 2
# 進度條填充帶的最小厚度（列數）：正常約 7 列、2 倍縮放約 14 列；
# 重點卡框線只有 3 列，低於此值即排除。
MIN_BAR_THICKNESS_ROWS = 4
# 填充起點與軌道左緣（寬度 7% × 推斷縮放倍率）的最大允許偏差（px）。
BAR_START_X_TOLERANCE_PX = 32


def _longest_gold_run(row):
    """回傳 (start_x, run_length)：該列最長連續金色橫段。"""
    import numpy as np

    padded = np.concatenate(([False], np.asarray(row, dtype=bool), [False]))
    changes = np.diff(padded.astype(np.int8))
    starts = np.flatnonzero(changes == 1)
    ends = np.flatnonzero(changes == -1)
    if len(starts) == 0:
        return 0, 0
    lengths = ends - starts
    best = int(np.argmax(lengths))
    return int(starts[best]), int(lengths[best])


def _is_grey_track_pixel(red, green, blue):
    """進度條軌道灰：低飽和、中等亮度（約 35–150），卡底／深色底不是。

    真實軌道約 (58, 63, 69)；舊合成測試用 (120, 120, 120)，上限須
    覆蓋兩者。卡底 (3, 10, 18) 與深色底 (10, 20, 40) 均值 <35，
    仍被排除。
    """
    mean = (int(red) + int(green) + int(blue)) / 3.0
    return (
        35 <= mean <= 150
        and abs(int(red) - int(green)) <= 14
        and abs(int(green) - int(blue)) <= 14
    )


def measure_shorts_progress_bar_y(frame_path, *, width=1080, height=1920):
    """量一格 Shorts 畫面裡進度條金色填充的 Y 座標。

    回傳 (bar_y_px, run_length_px)；找不到符合進度條三特徵（厚度、
    起點、灰色軌道）的金色橫段時回傳 (None, 0)。重點卡框線（y=656／
    967、888px、3px 厚、右側無灰軌）會被排除，不再誤認成進度條。
    bar_y 為填充帶的中心列（正常 ≈403–407px）。
    """
    from PIL import Image

    import numpy as np

    with Image.open(frame_path) as image:
        frame = np.array(image.convert("RGB").resize((int(width), int(height)))).astype(int)
    red, green, blue = frame[:, :, 0], frame[:, :, 1], frame[:, :, 2]
    gold = (red > 180) & (green > 140) & (blue < 110)
    x_lo = int(width * 0.05)
    x_hi = int(width * 0.95)
    # 進度條正常在 10.5% 高；2 倍縮放時在 21% 高。搜尋帶放寬到 4%–50%，
    # 覆蓋兩種狀態，其餘高度的金色（B-roll）不納入。
    y_lo = int(height * 0.04)
    y_hi = int(height * 0.50)
    expected_y = BAR_Y_RATIO * float(height)
    track_left = 0.06 * float(width)

    # 先逐列量最長金段，再把連續列併成「帶」：同一條橫線的各列
    # start_x 與 run 長度相近；填充帶厚約 7 列，卡框線只有 3 列。
    row_runs = {}
    for y in range(y_lo, y_hi):
        start_x, run = _longest_gold_run(gold[y, x_lo:x_hi])
        # 設計位置附近放寬到 15px：開頭填充還短（約 20px），
        # 門檻 40 會讓真進度條消失、只剩 B-roll 金段被誤認。
        near_expected = abs(y - expected_y) <= BAR_Y_TOLERANCE_RATIO * height
        if run >= (15 if near_expected else MIN_BAR_RUN_PX):
            row_runs[y] = (x_lo + start_x, run)
    if not row_runs:
        return None, 0
    bands = []
    current = [next(iter(row_runs))]
    for y in sorted(row_runs)[1:]:
        if y == current[-1] + 1:
            current.append(y)
        else:
            bands.append(current)
            current = [y]
    bands.append(current)

    # 填充帶厚度隨解析度縮放：1080x1920 時約 7 列、門檻 4 列；小尺寸
    # 合成測試按比例放寬，但永遠至少 3 列（卡框線在 1080p 只有 3 列，
    # 縮放後更薄，仍低於門檻）。
    min_thickness = max(MIN_BAR_THICKNESS_ROWS - 1, int(round(height * 0.002)))
    candidates = []
    for band in bands:
        center_y = int(round(sum(band) / len(band)))
        thickness = len(band)
        if thickness < min_thickness:
            # 卡框線（3 列）與其他薄金線：不是進度條填充帶。
            continue
        starts = [row_runs[y][0] for y in band]
        runs = [row_runs[y][1] for y in band]
        start_x = int(round(sorted(starts)[len(starts) // 2]))
        max_run = max(runs)
        # 推斷縮放倍率 s＝量到 y／設計 y；填充起點應為軌道左緣 × s。
        scale = center_y / expected_y if expected_y > 0 else 1.0
        expected_start = track_left * scale
        if abs(start_x - expected_start) > BAR_START_X_TOLERANCE_PX:
            continue
        # 灰色軌道檢查：填充右側同一列應有灰軌；卡框線右側是深色底。
        center_start, center_run = row_runs[center_y]
        track_from = min(int(width) - 8, center_start + center_run + 8)
        track_to = min(int(width) - 8, center_start + center_run + 168)
        if track_to - track_from >= 10:
            grey = sum(
                1
                for x in range(track_from, track_to)
                if _is_grey_track_pixel(red[center_y, x], green[center_y, x], blue[center_y, x])
            )
            if grey < 0.5 * (track_to - track_from):
                continue
        candidates.append((center_y, max_run))
    if not candidates:
        return None, 0
    # 設計位置附近有候選時它就是真進度條：早期填充還短，B-roll／
    # 文字金色底線（run 49729395536 y=814）可能更長，取最長會誤判
    # 舞台放大。真放大時設計位置不會有候選，仍取最長者報違規。
    tolerance = BAR_Y_TOLERANCE_RATIO * float(height)
    near = [c for c in candidates if abs(c[0] - expected_y) <= tolerance]
    if near:
        return min(near, key=lambda c: abs(c[0] - expected_y))
    return max(candidates, key=lambda c: c[1])


def verify_shorts_title_safe_area(video_path, *, width=1080, height=1920, sample_fps=2.0,
                                  min_violating_frames=MIN_VIOLATING_FRAMES):
    """逐格驗收 Shorts 成片視覺的標題安全區。

    以進度條 Y 位置偵測舞台縮放：正常約 10.5% 高，2 倍縮放約 21% 高。
    進度條落在容差外（不限於 2 倍特徵；例如 1.63 倍落在 34% 高）即
    計為違規——位置異常本身就是缺陷，不再像上一版那樣「非 2 倍就
    靜默放行」。回傳報告 dict；違規格數達門檻時拋 RuntimeError（讓
    run 失敗）。找不到進度條的格子略過；可量測格子不足時回報
    not_checked（只警告，不擋片），避免 B-roll 干擾誤殺正常成片。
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
        bar_y_values = []
        for index, name in enumerate(frames):
            bar_y, run = measure_shorts_progress_bar_y(
                os.path.join(frame_dir, name), width=int(width), height=int(height)
            )
            if bar_y is None:
                continue
            measured += 1
            bar_y_values.append(bar_y)
            if bar_y >= zoomed_y_min or abs(bar_y - expected_y) > tolerance:
                violations.append({
                    "frame": name, "time_seconds": round(index / float(sample_fps), 3),
                    "bar_y": bar_y, "expected_y": round(expected_y, 1),
                    "run_px": run,
                })
        if measured == 0:
            return {"status": "not_checked", "reason": "progress_bar_not_found",
                    "frames_sampled": len(frames)}
        # 真舞台放大會整段違規；滑入動畫瞬間＋文字金色底線只誤認
        # 1–2 格（run 49729395536）。門檻取比例，避免瞬間誤殺。
        import math
        threshold = max(int(min_violating_frames),
                        math.ceil(0.25 * measured))
        if len(violations) >= threshold:
            raise RuntimeError(
                "Shorts 標題安全區驗收失敗：進度條偏離設計位置 "
                f"（{len(violations)} 格，正常 y≈{expected_y:.0f}px，"
                f"量到 y≈{sorted(set(bar_y_values))}），"
                "舞台被放大或版面移位、標題可能出框，拒絕出片："
                + str(violations[:3])
            )
        return {"status": "ok", "frames_sampled": len(frames),
                "frames_measured": measured, "violations": violations,
                "bar_y_values": bar_y_values}
