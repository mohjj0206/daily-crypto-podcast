"""Shorts fps=30 連續動畫閘門（Mo 2026-12-25 13:33 定版）。

版型範本 Solana Shorts https://youtube.com/shorts/v4Rr5apHPCE
（1080x1920、30fps、42.77s）。成品交付前必須過本閘門：
- ffprobe r_frame_rate == 30（鎖定，不得 20/24/60 湊）；
- 連續幀 diff 靜止幀比例 <= 25%：270x480 gray 逐幀 mean abs diff
  < 0.05 視為靜止幀。原片實測 17%；2026-12-25 中午重做版因主播
  20fps 取幀＋資訊卡 progress 量化 20 階，靜止幀 33% 被本閘門擋。

CLI:
  python3 -m media.shorts_fps_gate <video.mp4> [--max-static-ratio 0.25]
輸出 JSON，exit 0 = 通過，exit 1 = 擋下。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

TEMPLATE_SOURCE = "v4Rr5apHPCE"
REQUIRED_FPS = 30
STATIC_DIFF_THRESHOLD = 0.05  # mean abs diff（0-255 gray）低於此 = 靜止幀
STATIC_RATIO_MAX = 0.25
DIFF_WIDTH, DIFF_HEIGHT = 270, 480
# 原片/反例實測（2026-12-25 量測，寫死供對照，不得放寬門檻遷就成品）
REFERENCE_STATIC_RATIO = 0.17
REJECTED_EXAMPLE_STATIC_RATIO = 0.33


def parse_frame_rate(rate: str) -> float:
    """'30/1' / '30000/1001' -> float；無效回 0。"""
    try:
        return float(Fraction(str(rate).strip()))
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe_fps(path: str | Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate",
         "-of", "json", str(path)],
        text=True)
    streams = json.loads(out).get("streams") or []
    if not streams:
        raise ValueError(f"no video stream: {path}")
    return parse_frame_rate(streams[0].get("r_frame_rate", "0/1"))


def static_ratio_from_diffs(diffs, threshold: float = STATIC_DIFF_THRESHOLD):
    """由逐幀 mean abs diff 序列算靜止比例（純函數，供測試/mock）。"""
    diffs = list(diffs)
    if not diffs:
        return 0.0, 0, 0
    static = sum(1 for d in diffs if d < threshold)
    return static / len(diffs), static, len(diffs)


def frame_diffs(path: str | Path, width: int = DIFF_WIDTH,
                height: int = DIFF_HEIGHT) -> list[float]:
    """270x480 gray 逐幀 mean abs diff（串流讀取，不整片載入）。"""
    frame_size = width * height
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-vf", f"scale={width}:{height},format=gray",
         "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE)
    assert proc.stdout is not None
    diffs: list[float] = []
    prev: bytes | None = None
    try:
        while True:
            frame = proc.stdout.read(frame_size)
            if len(frame) < frame_size:
                break
            if prev is not None:
                try:
                    import numpy as np
                    diffs.append(float(np.mean(np.abs(
                        np.frombuffer(frame, dtype=np.uint8).astype(np.int16)
                        - np.frombuffer(prev, dtype=np.uint8).astype(np.int16)))))
                except ImportError:
                    diffs.append(
                        sum(abs(a - b) for a, b in zip(frame, prev))
                        / frame_size)
            prev = frame
    finally:
        proc.stdout.close()
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg frame decode failed: {path}")
    return diffs


def evaluate(fps: float, diffs,
             max_static_ratio: float = STATIC_RATIO_MAX,
             threshold: float = STATIC_DIFF_THRESHOLD) -> dict:
    """純邏輯判定（供測試）：fps 必須恰 30，靜止比例不得超門檻。"""
    ratio, static, total = static_ratio_from_diffs(diffs, threshold)
    fps_ok = abs(fps - REQUIRED_FPS) < 0.01
    static_ok = total > 0 and ratio <= max_static_ratio
    reasons = []
    if not fps_ok:
        reasons.append(f"fps {fps:g} != {REQUIRED_FPS}（原片鎖定 30）")
    if total == 0:
        reasons.append("無可量測幀（影片太短或解碼失敗）")
    elif not static_ok:
        reasons.append(
            f"靜止幀比例 {ratio:.1%} > 門檻 {max_static_ratio:.0%}"
            f"（原片 {REFERENCE_STATIC_RATIO:.0%}；疑似 20fps 取幀/"
            "progress 量化/重複幀湊 30）")
    return {
        "ok": fps_ok and static_ok,
        "template_source": TEMPLATE_SOURCE,
        "fps": fps,
        "required_fps": REQUIRED_FPS,
        "fps_ok": fps_ok,
        "static_frame_ratio": round(ratio, 4),
        "static_frames": static,
        "diff_frames": total,
        "static_ratio_max": max_static_ratio,
        "static_diff_threshold": threshold,
        "reference_static_ratio": REFERENCE_STATIC_RATIO,
        "reasons": reasons,
    }


def check_shorts_fps(path: str | Path,
                     max_static_ratio: float = STATIC_RATIO_MAX) -> dict:
    fps = probe_fps(path)
    diffs = frame_diffs(path)
    result = evaluate(fps, diffs, max_static_ratio=max_static_ratio)
    result["path"] = str(path)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video")
    ap.add_argument("--max-static-ratio", type=float,
                    default=STATIC_RATIO_MAX)
    args = ap.parse_args(argv)
    result = check_shorts_fps(args.video,
                              max_static_ratio=args.max_static_ratio)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
