"""J-R2 pixel acceptance for comparison titles.

Usage:
    python3 scripts/measure_comparison_title.py \
        --video story_main.mp4 \
        --title "冷熱區間：低於 1、高於 3.5，各自代表什麼" \
        --timestamps 215,235,255

For each timestamp, extract the frame and measure the title text bbox:
- with tesseract (if installed): OCR word boxes matching the expected title;
- otherwise: bright-text bbox inside the title band (y 130-290 at 1080p).

Exit codes: 0 PASS (every measured bbox fully inside x in [40, 1880]),
1 FAIL (a measured bbox touches or crosses the safe-area edge),
2 SKIP (nothing measurable at a timestamp: no OCR and no isolated bright text).

A SKIP is never a PASS: the caller must not treat an unmeasured title as
verified. This script is for full-render acceptance, not for
scripts/small_scale_verify.py.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

SAFE_LEFT = 40
SAFE_RIGHT = 1880
TITLE_BAND = (130, 290)


def _extract_frame(video, seconds, out_path):
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-ss", f"{seconds:.3f}",
            "-i", video, "-frames:v", "1", out_path,
        ],
        check=True, capture_output=True, timeout=60,
    )
    return out_path


def _ocr_title_bbox(frame_path, title):
    """Return (left, top, right, bottom) in 1920x1080 coords, or None."""
    if not shutil.which("tesseract"):
        return None
    try:
        result = subprocess.run(
            ["tesseract", frame_path, "stdout", "--psm", "6", "tsv"],
            check=True, capture_output=True, text=True, timeout=60,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    wanted = {ch for ch in title if ch.strip()}
    boxes = []
    lines = result.stdout.splitlines()
    if not lines:
        return None
    header = lines[0].split("\t")
    try:
        text_i = header.index("text")
        left_i = header.index("left")
        top_i = header.index("top")
        width_i = header.index("width")
        height_i = header.index("height")
        conf_i = header.index("conf")
    except ValueError:
        return None
    for row in lines[1:]:
        parts = row.split("\t")
        if len(parts) <= max(text_i, left_i, top_i, width_i, height_i, conf_i):
            continue
        word = parts[text_i].strip()
        if not word:
            continue
        try:
            conf = float(parts[conf_i])
            left, top = int(parts[left_i]), int(parts[top_i])
            width, height = int(parts[width_i]), int(parts[height_i])
        except ValueError:
            continue
        if conf < 0:
            continue
        # A word counts as title text when it shares characters with the title.
        if not (set(word) & wanted):
            continue
        if not (TITLE_BAND[0] - 40 <= top <= TITLE_BAND[1] + 40):
            continue
        boxes.append((left, top, left + width, top + height))
    if not boxes:
        return None
    left = min(box[0] for box in boxes)
    top = min(box[1] for box in boxes)
    right = max(box[2] for box in boxes)
    bottom = max(box[3] for box in boxes)
    return (left, top, right, bottom)


def _bright_text_bbox(frame_path):
    """Fallback when tesseract is missing: bbox of bright pixels in the title band.

    Returns None when the band is too uniformly bright to isolate text
    (background contamination), so the caller reports SKIP instead of
    guessing.
    """
    try:
        from PIL import Image
    except ImportError:
        return None
    with Image.open(frame_path) as image:
        image = image.convert("L")
        width, height = image.size
        scale_x = 1920 / max(1, width)
        band_top = int(TITLE_BAND[0] / scale_x) if scale_x else TITLE_BAND[0]
        band_bottom = int(TITLE_BAND[1] / scale_x) if scale_x else TITLE_BAND[1]
        band = image.crop((0, band_top, width, band_bottom))
        pixels = band.load()
        min_x, max_x, min_y, max_y = width, -1, band_bottom - band_top, -1
        bright_count = 0
        for y in range(band.height):
            for x in range(band.width):
                if pixels[x, y] > 200:
                    bright_count += 1
                    if x < min_x:
                        min_x = x
                    if x > max_x:
                        max_x = x
                    if y < min_y:
                        min_y = y
                    if y > max_y:
                        max_y = y
        if bright_count == 0 or max_x < 0:
            return None
        # Near-full-width brightness means the background itself is bright
        # (e.g. a whiteboard clip): text cannot be isolated, report SKIP.
        if max_x - min_x > width * 0.9:
            return None
        return (
            round(min_x * scale_x),
            round((band_top + min_y) * scale_x),
            round(max_x * scale_x),
            round((band_top + max_y) * scale_x),
        )


def measure_title(video, title, timestamps):
    """Measure the title bbox at each timestamp.

    Returns (status, measurements) where status is one of
    "pass" / "fail" / "skip" and measurements is a list of dicts.
    """
    measurements = []
    overall = "pass"
    with tempfile.TemporaryDirectory(prefix="measure_title_") as directory:
        for seconds in timestamps:
            frame_path = os.path.join(directory, f"frame-{seconds:.0f}.jpg")
            try:
                _extract_frame(video, seconds, frame_path)
            except (subprocess.SubprocessError, OSError) as error:
                measurements.append({
                    "timestamp": seconds, "status": "skip",
                    "reason": f"frame_extraction_failed:{error}",
                })
                overall = "skip" if overall == "pass" else overall
                continue
            bbox = _ocr_title_bbox(frame_path, title)
            method = "ocr" if bbox is not None else "bright_bbox"
            if bbox is None:
                bbox = _bright_text_bbox(frame_path)
            if bbox is None:
                measurements.append({
                    "timestamp": seconds, "status": "skip",
                    "reason": "title_not_measurable",
                })
                if overall == "pass":
                    overall = "skip"
                continue
            left, _top, right, _bottom = bbox
            inside = left >= SAFE_LEFT and right <= SAFE_RIGHT
            measurements.append({
                "timestamp": seconds,
                "status": "pass" if inside else "fail",
                "method": method,
                "bbox": [int(left), int(_top), int(right), int(_bottom)],
                "safe_area": [SAFE_LEFT, SAFE_RIGHT],
            })
            if not inside:
                overall = "fail"
    return overall, measurements


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True, help="Rendered video file")
    parser.add_argument("--title", required=True, help="Expected title text")
    parser.add_argument(
        "--timestamps", required=True,
        help="Comma-separated seconds, e.g. 215,235,255",
    )
    parser.add_argument("--json", default="", help="Optional JSON report path")
    args = parser.parse_args(argv)
    timestamps = [float(value) for value in args.timestamps.split(",") if value.strip()]
    if not timestamps:
        print("no timestamps given", file=sys.stderr)
        return 2
    status, measurements = measure_title(args.video, args.title, timestamps)
    report = {"video": args.video, "title": args.title, "status": status, "measurements": measurements}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    return {"pass": 0, "fail": 1, "skip": 2}[status]


if __name__ == "__main__":
    raise SystemExit(main())
