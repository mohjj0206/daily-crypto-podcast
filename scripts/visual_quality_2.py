"""Visual Quality 2.0: validate final subtitle geometry/timing and export clean review frames."""
from __future__ import annotations

import argparse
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


def inspect_ass(path, *, min_y_ratio=0.78, max_y_ratio=0.99):
    """Reject overlapping captions, malformed timing, and subtitle anchors outside safe area.

    ASS \\pos coordinates identify the alignment anchor, not the glyph's visual
    center. The daily renderer uses bottom-center alignment at y=1062/1080;
    allowing the anchor through 99% preserves its 18px bottom inset while
    still rejecting anchors at or beyond the frame edge.
    """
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
    """Compatibility stub: OCR is optional and disabled for video production."""
    return {
        "available": False,
        "enabled": False,
        "method": "disabled_ass_geometry_and_human_review",
        "text_items": [],
        "footer_text_rows": 0,
        "edge_hits": [],
        "overlapping_text_pairs": [],
        "warning": "ocr_disabled_not_required",
    }


def _is_outro_branding_frame(frame, duration):
    """The final five seconds are the branded outro; logo text is not slide copy."""
    try:
        return float(frame.get("timestamp_seconds", 0)) >= max(0.0, float(duration) - 5.0)
    except (TypeError, ValueError):
        return False


def run_visual_quality(pipeline, video_path, subtitle_path, output_dir):
    subtitle = inspect_ass(subtitle_path)
    frames = export_review_frames(video_path, output_dir)
    report = {
        "schema_version": 3,
        "pipeline": pipeline,
        "video": video_path,
        "subtitle_file": subtitle_path,
        "subtitle": subtitle,
        "frame_review": frames,
        "ocr_review": {
            "enabled": False,
            "available_frame_count": 0,
            "unavailable_frame_count": len(frames.get("frames") or []),
            "possible_duplicate_caption_frames": [],
            "text_edge_frames": [],
            "text_overlap_frames": [],
            "hard_text_overlap_frames": [],
            "outro_branding_overlap_advisory_frames": [],
            "method": "disabled; subtitle ASS geometry is validated by code and rendered frames are retained for review",
        },
        "status": "passed" if subtitle["status"] == "passed" else "failed",
        "limitations": [
            "Frame extraction verifies that clean source frames exist and creates human-review evidence.",
            "Subtitle timing/position is validated from ASS data; Revideo text geometry is validated before rendering.",
            "OCR is disabled and does not block rendering or publishing.",
            "Chart semantic correctness, brand aesthetics and B-roll relevance remain reviewable from exported frames.",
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
        raise RuntimeError("Visual Quality 2.0 frame/subtitle validation failed; see visual_quality_2_report.json")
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
