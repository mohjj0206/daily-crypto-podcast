"""Visual Quality 2.0: validate final subtitle geometry/timing and export clean review frames."""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import subprocess
from pathlib import Path


def _ass_seconds(value):
    match = re.fullmatch(r"(\d+):(\d{2}):(\d{2})\.(\d{2})", value.strip())
    if not match:
        raise ValueError(f"Invalid ASS timestamp: {value}")
    hours, minutes, seconds, centiseconds = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds + centiseconds / 100


def inspect_ass(path, *, min_y_ratio=0.78, max_y_ratio=0.97):
    """Reject overlapping captions, malformed timing, and subtitle anchors outside safe area."""
    source = Path(path).read_text(encoding="utf-8-sig")
    width_match = re.search(r"(?im)^PlayResX:\s*(\d+)", source)
    height_match = re.search(r"(?im)^PlayResY:\s*(\d+)", source)
    if not width_match or not height_match:
        raise ValueError("ASS missing PlayResX/PlayResY")
    width, height = int(width_match.group(1)), int(height_match.group(1))
    if width <= 0 or height <= 0:
        raise ValueError("ASS canvas dimensions must be positive")

    events = []
    errors = []
    for line_number, line in enumerate(source.splitlines(), 1):
        if not line.startswith("Dialogue:"):
            continue
        fields = line.split(",", 9)
        if len(fields) != 10:
            errors.append({"code": "malformed_dialogue", "line": line_number})
            continue
        try:
            start, end = _ass_seconds(fields[1]), _ass_seconds(fields[2])
        except ValueError:
            errors.append({"code": "invalid_timing", "line": line_number})
            continue
        if end <= start:
            errors.append({"code": "non_positive_duration", "line": line_number})
            continue
        text = fields[9]
        position = re.search(r"\\pos\((-?\d+),\s*(-?\d+)\)", text)
        if not position:
            errors.append({"code": "subtitle_position_missing", "line": line_number})
        else:
            x, y = map(int, position.groups())
            if not (0.05 * width <= x <= 0.95 * width):
                errors.append({"code": "subtitle_x_outside_safe_area", "line": line_number, "x": x})
            if not (min_y_ratio * height <= y <= max_y_ratio * height):
                errors.append({"code": "subtitle_y_outside_safe_area", "line": line_number, "y": y})
        events.append({"start": start, "end": end, "text": re.sub(r"\{[^}]*\}", "", text).strip(), "line": line_number})

    events.sort(key=lambda item: (item["start"], item["end"]))
    for previous, current in zip(events, events[1:]):
        overlap = previous["end"] - current["start"]
        if overlap > 0.08 and previous["text"] and current["text"]:
            errors.append({
                "code": "overlapping_subtitle_events",
                "lines": [previous["line"], current["line"]],
                "overlap_seconds": round(overlap, 3),
                "texts": [previous["text"], current["text"]],
            })
    return {
        "canvas": {"width": width, "height": height},
        "event_count": len(events),
        "overlap_count": sum(1 for item in errors if item["code"] == "overlapping_subtitle_events"),
        "errors": errors,
        "status": "failed" if errors else "passed",
    }


def _timeline_review_samples(timeline_path, duration, *, max_samples=24):
    """Sample each rendered slide after its final text reveal, not just fixed video quarters."""
    path = Path(timeline_path) if timeline_path else None
    if path is None or not path.is_file():
        return []
    try:
        timeline = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(timeline, list):
        return []
    candidates = []
    for item in timeline:
        if not isinstance(item, dict):
            continue
        try:
            start = float(item.get("start_seconds") or 0.0)
            scene_duration = float(item.get("duration_seconds") or 0.0)
            reveals = [
                float(value) for value in (item.get("insight_reveal_seconds") or [])
                if value is not None
            ]
        except (TypeError, ValueError):
            continue
        if scene_duration <= 0 or start < 0:
            continue
        offset = max(reveals) + 0.45 if reveals else scene_duration * 0.72
        timestamp = min(start + max(0.5, offset), start + scene_duration - 0.15, duration - 0.15)
        if timestamp < 0 or timestamp >= duration:
            continue
        candidates.append({
            "timestamp_seconds": round(timestamp, 3),
            "page": item.get("page"),
            "kind": "slide_after_final_reveal",
        })
    candidates.sort(key=lambda item: item["timestamp_seconds"])
    # Bound OCR/runtime cost on long episodes while preserving coverage across the deck.
    if len(candidates) > max_samples:
        indexes = [
            round(index * (len(candidates) - 1) / max(1, max_samples - 1))
            for index in range(max_samples)
        ]
        candidates = [candidates[index] for index in sorted(set(indexes))]
    return candidates


def export_review_frames(video_path, output_dir, *, sample_count=8):
    """Extract evenly distributed clean frames from the MP4 itself (never a player screenshot)."""
    video = Path(video_path)
    if not video.is_file() or video.stat().st_size <= 0:
        raise FileNotFoundError(f"Rendered video not found: {video_path}")
    duration_text = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(video),
    ], text=True).strip()
    duration = float(duration_text)
    if duration <= 0:
        raise ValueError("Rendered video duration must be positive")
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    frames = []
    # Always inspect the opening/closing brand cards, even for 90-minute episodes.
    review_fractions = (0.02, 0.08, 0.25, 0.50, 0.75, 0.90, 0.97, 0.995)
    if sample_count == 8 and duration >= 60:
        timestamps = [
            min(6.0, duration * 0.02), min(12.0, duration * 0.04),
            duration * 0.25, duration * 0.50, duration * 0.75, duration * 0.90,
            max(0.0, duration - 12.0), max(0.0, duration - 3.0),
        ]
        timestamps = sorted(set(round(value, 3) for value in timestamps))
    elif sample_count == len(review_fractions):
        timestamps = [duration * fraction for fraction in review_fractions]
    else:
        timestamps = [duration * (index + 1) / (sample_count + 1) for index in range(sample_count)]
    timeline_path = Path("story_visual_timeline.json")
    timeline_samples = _timeline_review_samples(timeline_path, duration)
    frame_metadata = {}
    for sample in timeline_samples:
        key = round(float(sample["timestamp_seconds"]), 3)
        frame_metadata[key] = {key: value for key, value in sample.items() if key != "timestamp_seconds"}
    timestamps = sorted(set(timestamps) | set(frame_metadata))
    for index, timestamp in enumerate(timestamps):
        output = target / f"frame_{index + 1:02d}_{timestamp:08.2f}s.jpg"
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-ss", f"{timestamp:.3f}",
            "-i", str(video), "-frames:v", "1", "-q:v", "2", str(output),
        ], check=True, timeout=45)
        if not output.is_file() or output.stat().st_size < 1024:
            raise RuntimeError(f"Review frame extraction failed: {output}")
        frames.append({
            "timestamp_seconds": round(timestamp, 3),
            "path": str(output),
            **frame_metadata.get(round(timestamp, 3), {"kind": "fixed_interval"}),
        })
    return {
        "duration_seconds": round(duration, 3),
        "sample_count": len(frames),
        "timeline_sample_count": len(timeline_samples),
        "frames": frames,
    }


def _ocr_review_frame(frame_path, *, width=1920, height=1080):
    """Record actual final-frame text boxes and detect multiple caption rows in the footer."""
    result = {"available": False, "text_items": [], "footer_text_rows": 0, "edge_hits": [], "overlapping_text_pairs": []}
    try:
        completed = subprocess.run(
            ["tesseract", frame_path, "stdout", "-l", "chi_tra+eng", "--psm", "11", "tsv"],
            check=True, capture_output=True, text=True, timeout=45,
        )
        rows = csv.DictReader(io.StringIO(completed.stdout), delimiter="\t")
        footer_centers = []
        line_boxes = {}
        for row in rows:
            if row.get("level") != "5" or not (row.get("text") or "").strip():
                continue
            try:
                confidence = float(row.get("conf", "-1"))
                left, top = int(row["left"]), int(row["top"])
                box_width, box_height = int(row["width"]), int(row["height"])
            except (TypeError, ValueError, KeyError):
                continue
            text_value = row["text"].strip()
            if confidence < 35 or box_width <= 0 or box_height <= 0:
                continue
            # Tesseract often turns decorative strokes, border corners and tiny
            # compression artifacts into punctuation. They are not reliable
            # evidence of colliding editorial text, so exclude them up front.
            if box_height < 14 or box_width < 12:
                continue
            if re.fullmatch(r"[\W_]+", text_value, flags=re.UNICODE) and box_width < 64:
                continue
            item = {
                "text": text_value, "confidence": round(confidence, 1),
                "bbox": [left, top, left + box_width, top + box_height],
            }
            result["text_items"].append(item)
            line_key = (
                row.get("page_num"), row.get("block_num"),
                row.get("par_num"), row.get("line_num"),
            )
            line_boxes.setdefault(line_key, []).append(item)
            if left < 8 or top < 8 or left + box_width > width - 8 or top + box_height > height - 8:
                result["edge_hits"].append(item)
            center_y = top + box_height / 2
            if top >= int(height * 0.80):
                footer_centers.append(center_y)
        grouped = []
        for center in sorted(footer_centers):
            if not grouped or center - grouped[-1][-1] > 18:
                grouped.append([center])
            else:
                grouped[-1].append(center)
        result["footer_text_rows"] = len(grouped)
        # Group OCR tokens by Tesseract block/paragraph/line. Adjacent CJK tokens on
        # one rendered line are not independent text elements and must never
        # trigger an overlap warning merely because their OCR boxes touch.
        grouped_lines = []
        for key, items in line_boxes.items():
            if not items:
                continue
            grouped_lines.append({
                "key": key,
                "text": "".join(item["text"] for item in items),
                "bbox": [
                    min(item["bbox"][0] for item in items),
                    min(item["bbox"][1] for item in items),
                    max(item["bbox"][2] for item in items),
                    max(item["bbox"][3] for item in items),
                ],
                "word_count": len(items),
            })
        # Detect collisions between distinct OCR tokens on the SAME baseline.
        # The previous implementation collapsed every line into one union box,
        # making intra-line collisions mathematically invisible.
        for line_key, items in line_boxes.items():
            ordered = sorted(items, key=lambda item: (item["bbox"][0], item["bbox"][1]))
            for item_index, first_item in enumerate(ordered):
                fl, ft, fr, fb = first_item["bbox"]
                first_text = re.sub(r"[\\W_]+", "", first_item["text"], flags=re.UNICODE)
                for second_item in ordered[item_index + 1:]:
                    sl, st, sr, sb = second_item["bbox"]
                    if sl >= fr:
                        break
                    second_text = re.sub(r"[\\W_]+", "", second_item["text"], flags=re.UNICODE)
                    if not first_text or not second_text:
                        continue
                    iw = min(fr, sr) - max(fl, sl)
                    ih = min(fb, sb) - max(ft, st)
                    if iw < 8 or ih < 5:
                        continue
                    first_area = max(1, (fr - fl) * (fb - ft))
                    second_area = max(1, (sr - sl) * (sb - st))
                    overlap_ratio = iw * ih / float(min(first_area, second_area))
                    # Ignore nested OCR alternatives (a whole word plus a
                    # duplicate character/substring recognized inside it).
                    nested = (
                        first_text in second_text or second_text in first_text
                    ) and overlap_ratio >= 0.72
                    if nested or overlap_ratio < 0.22:
                        continue
                    result["overlapping_text_pairs"].append({
                        "first": first_item["text"],
                        "second": second_item["text"],
                        "first_bbox": first_item["bbox"],
                        "second_bbox": second_item["bbox"],
                        "overlap_pixels": [iw, ih],
                        "overlap_ratio_of_smaller_box": round(overlap_ratio, 3),
                        "collision_scope": "same_line_tokens",
                        "line_key": list(line_key),
                    })

        for index, first in enumerate(grouped_lines):
            fl, ft, fr, fb = first["bbox"]
            for second in grouped_lines[index + 1:]:
                sl, st, sr, sb = second["bbox"]
                # The lower 20% is reserved for subtitle/host composition.
                # Avatar artwork and burned subtitles routinely overlap OCR
                # boxes there; subtitle geometry is validated independently by
                # inspect_ass(), so do not treat that band as slide-text collision.
                if (ft + fb) / 2 >= height * 0.80 or (st + sb) / 2 >= height * 0.80:
                    continue
                first_text = re.sub(r"[\W_]+", "", first["text"], flags=re.UNICODE)
                second_text = re.sub(r"[\W_]+", "", second["text"], flags=re.UNICODE)
                # OCR can split one visual phrase into nested/duplicated boxes
                # on adjacent baselines. This is a recognizer artifact, not two
                # independent text blocks colliding on the rendered frame.
                if (first_text and second_text and
                    (first_text in second_text or second_text in first_text) and
                    abs((ft + fb) / 2 - (st + sb) / 2) <= 18):
                    continue
                iw = min(fr, sr) - max(fl, sl)
                ih = min(fb, sb) - max(ft, st)
                if iw <= 0 or ih <= 0:
                    continue
                intersection = iw * ih
                first_area = max(1, (fr - fl) * (fb - ft))
                second_area = max(1, (sr - sl) * (sb - st))
                overlap_ratio = intersection / float(min(first_area, second_area))
                if iw >= 8 and ih >= 5 and overlap_ratio >= 0.18:
                    result["overlapping_text_pairs"].append({
                        "first": first["text"], "second": second["text"],
                        "first_bbox": first["bbox"], "second_bbox": second["bbox"],
                        "overlap_pixels": [iw, ih],
                        "overlap_ratio_of_smaller_box": round(overlap_ratio, 3),
                    })
        footer_caption_centers = []
        for line in grouped_lines:
            left, top, right, bottom = line["bbox"]
            center_x = (left + right) / 2
            if (
                top >= int(height * 0.82)
                and bottom <= int(height * 0.95)
                and 0.20 * width <= center_x <= 0.80 * width
                and ((right - left) >= int(width * 0.18) or len(line["text"]) >= 10)
            ):
                footer_caption_centers.append((top + bottom) / 2)
        footer_caption_rows = []
        for center in sorted(footer_caption_centers):
            if not footer_caption_rows or center - footer_caption_rows[-1][-1] > 18:
                footer_caption_rows.append([center])
            else:
                footer_caption_rows[-1].append(center)
        result["footer_text_rows"] = len(footer_caption_rows)
        result["multiple_footer_text_rows"] = len(footer_caption_rows) > 1
        result["text_line_groups"] = grouped_lines
        result["available"] = True
    except (OSError, subprocess.SubprocessError):
        result["warning"] = "tesseract_unavailable"
    return result


def _is_outro_branding_frame(frame, duration):
    """The final five seconds are the branded outro; logo text is not slide copy."""
    try:
        return float(frame.get("timestamp_seconds", 0)) >= max(0.0, float(duration) - 5.0)
    except (TypeError, ValueError):
        return False


def run_visual_quality(pipeline, video_path, subtitle_path, output_dir):
    subtitle = inspect_ass(subtitle_path)
    frames = export_review_frames(video_path, output_dir)
    for frame in frames["frames"]:
        frame["ocr"] = _ocr_review_frame(frame["path"])
    ocr_available = [frame["ocr"] for frame in frames["frames"] if frame["ocr"]["available"]]
    possible_duplicate_caption_frames = [
        index + 1 for index, frame in enumerate(frames["frames"])
        if frame["ocr"].get("multiple_footer_text_rows")
    ]
    ocr_edge_frames = [
        index + 1 for index, frame in enumerate(frames["frames"])
        if frame["ocr"].get("edge_hits")
    ]
    text_overlap_frames = [
        index + 1 for index, frame in enumerate(frames["frames"])
        if frame["ocr"].get("overlapping_text_pairs")
    ]
    # Branded logo artwork in the outro can be OCR'd as intersecting words.
    # Keep those findings in the report for transparency, but do not fail a
    # production run on text embedded in the channel mascot/logo image.
    outro_branding_overlap_frames = [
        index + 1 for index, frame in enumerate(frames["frames"])
        if frame["ocr"].get("overlapping_text_pairs")
        and _is_outro_branding_frame(frame, frames["duration_seconds"])
    ]
    hard_text_overlap_frames = [
        frame_index for frame_index in text_overlap_frames
        if frame_index not in outro_branding_overlap_frames
    ]
    report = {
        "schema_version": 2,
        "pipeline": pipeline,
        "video": video_path,
        "subtitle_file": subtitle_path,
        "subtitle": subtitle,
        "frame_review": frames,
        "ocr_review": {
            "available_frame_count": len(ocr_available),
            "unavailable_frame_count": len(frames["frames"]) - len(ocr_available),
            "possible_duplicate_caption_frames": possible_duplicate_caption_frames,
            "text_edge_frames": ocr_edge_frames,
            "text_overlap_frames": text_overlap_frames,
            "hard_text_overlap_frames": hard_text_overlap_frames,
            "outro_branding_overlap_advisory_frames": outro_branding_overlap_frames,
            "method": "Tesseract TSV checks partial token collisions within the same line and intersections between distinct lines; nested OCR alternatives and lower subtitle/avatar band are excluded; outro logo collisions are advisory",
        },
        "status": (
            "failed"
            if subtitle["status"] != "passed"
            or possible_duplicate_caption_frames
            or ocr_edge_frames
            or hard_text_overlap_frames
            or len(ocr_available) != len(frames["frames"])
            else "passed"
        ),
        "limitations": [
            "Frame extraction verifies clean source frames and creates human-review evidence.",
            "Chart semantic correctness, brand aesthetics and B-roll content relevance still require review of the exported frame evidence.",
        ],
    }
    Path("visual_quality_2_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("[Visual Quality 2.0] " + json.dumps({
        "pipeline": pipeline, "status": report["status"],
        "subtitle_events": subtitle["event_count"],
        "subtitle_errors": len(subtitle["errors"]),
        "review_frames": frames["sample_count"],
    }, ensure_ascii=False))
    if report["status"] != "passed":
        raise RuntimeError("Visual Quality 2.0 subtitle validation failed; see visual_quality_2_report.json")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pipeline", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--subtitles", required=True)
    parser.add_argument("--frames", required=True)
    args = parser.parse_args()
    run_visual_quality(args.pipeline, args.video, args.subtitles, args.frames)


if __name__ == "__main__":
    main()
