"""Pixel-level OCR audit for Revideo scene MP4s.

This is a layout/readability screen, not semantic proof. OCR coordinates come
from an actual decoded frame; declared JSX geometry is reported separately.
"""
import csv
import io
import os
import subprocess
import tempfile


# Tesseract may emit isolated punctuation/edge noise at low confidence.
# Preserve raw detections for diagnostics, but require stronger evidence before
# a pixel coordinate can hard-fail a production slide.
OCR_METRIC_MIN_CONFIDENCE = 35.0
# Typography decisions need stronger OCR evidence than text-presence diagnostics.
# Low-confidence fragments remain visible in diagnostics but cannot fail a slide.
OCR_TYPOGRAPHY_MIN_CONFIDENCE = 75.0
OCR_EDGE_MIN_CONFIDENCE = 75.0


def audit_revideo_pixels(video_path, duration_seconds, *, media_role="native",
                         width=1920, height=1080):
    result = {
        "available": False,
        "sample_timestamp_seconds": None,
        "ocr_word_count": 0,
        "ocr_text_items": [],
        "ocr_confidence_mean": None,
        "text_occupied_bbox_ratio": None,
        "text_bbox": None,
        "text_bottom_ratio": None,
        "minimum_glyph_height_px_estimate": None,
        "median_glyph_height_px_estimate": None,
        "small_text_count": 0,
        "edge_risk": False,
        "edge_evidence_count": 0,
        "low_confidence_ocr_ignored_count": 0,
        "subtitle_safe_zone_overlap": False,
        "passed": None,
        "warnings": [],
    }
    if not os.path.isfile(video_path):
        result["warnings"].append("rendered_scene_missing")
        return result
    try:
        duration = max(0.0, float(duration_seconds or 0.0))
        # A single midpoint misses text that appears during reveal/transition.
        # Inspect three stable interior frames and aggregate the worst evidence.
        sample_times = sorted(set(
            round(max(0.0, min(duration, duration * ratio)), 3)
            for ratio in (0.20, 0.50, 0.80)
        ))
        result["sample_timestamp_seconds"] = sample_times[1] if sample_times else 0.0
        result["sample_timestamps_seconds"] = sample_times
        rows = []
        per_frame_boxes = []
        with tempfile.TemporaryDirectory(prefix="revideo_pixel_audit_") as directory:
            for sample_index, timestamp in enumerate(sample_times):
                frame = os.path.join(directory, f"frame_{sample_index}.png")
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-ss", f"{timestamp:.3f}",
                     "-i", video_path, "-frames:v", "1", "-vf",
                     f"scale={int(width)}:{int(height)}", frame],
                    check=True, capture_output=True, timeout=30,
                )
                completed = subprocess.run(
                    ["tesseract", frame, "stdout", "-l", "chi_tra+eng",
                     "--psm", "11", "tsv"],
                    check=True, capture_output=True, text=True, timeout=45,
                )
                frame_rows = list(csv.DictReader(
                    io.StringIO(completed.stdout), delimiter="\t"
                ))
                rows.extend(frame_rows)
                per_frame_boxes.append(frame_rows)
        boxes, confidences, heights, text_items = [], [], [], []
        raw_boxes, edge_boxes = [], []
        for row in rows:
            if row.get("level") != "5" or not (row.get("text") or "").strip():
                continue
            try:
                confidence = float(row.get("conf", "-1"))
                left, top = int(row["left"]), int(row["top"])
                box_width, box_height = int(row["width"]), int(row["height"])
            except (TypeError, ValueError, KeyError):
                continue
            text = (row.get("text") or "").strip()
            if confidence < 0 or box_width <= 0 or box_height <= 0 or not text:
                continue
            box = (left, top, left + box_width, top + box_height)
            raw_boxes.append(box)
            text_items.append({
                "text": text,
                "confidence": round(confidence, 2),
                "bbox": {
                    "left": left, "top": top,
                    "right": left + box_width, "bottom": top + box_height,
                    "width": box_width, "height": box_height,
                },
                "used_for_layout_metrics": confidence >= OCR_METRIC_MIN_CONFIDENCE,
                "used_for_edge_failure": (
                    confidence >= OCR_EDGE_MIN_CONFIDENCE
                    and (len(text) >= 2 or box_height >= 24)
                ),
            })
            if confidence >= OCR_METRIC_MIN_CONFIDENCE:
                boxes.append(box)
                confidences.append(confidence)
                # Tesseract can label thin decorative strokes, card borders,
                # separators and antialiasing fragments as 4-8px "words".
                # Preserve those detections in ocr_text_items for diagnostics,
                # but do not treat sub-10px fragments as actual typography.
                if confidence >= OCR_TYPOGRAPHY_MIN_CONFIDENCE and box_height >= 10:
                    heights.append(box_height)
            if (
                confidence >= OCR_EDGE_MIN_CONFIDENCE
                and (len(text) >= 2 or box_height >= 24)
                and (
                    left < 12 or top < 12
                    or left + box_width > width - 12
                    or top + box_height > height - 12
                )
            ):
                edge_boxes.append(box)

        result["available"] = True
        result["ocr_word_count"] = len(raw_boxes)
        result["ocr_metric_word_count"] = len(boxes)
        result["low_confidence_ocr_ignored_count"] = len(raw_boxes) - len(boxes)
        result["edge_evidence_count"] = len(edge_boxes)
        # Detect OCR word-box collisions within each sampled frame. Never
        # compare boxes across different timestamps (they are different layouts).
        severe_overlaps = []
        for frame_index, frame_rows in enumerate(per_frame_boxes):
            frame_boxes = []
            for row in frame_rows:
                if row.get("level") != "5" or not (row.get("text") or "").strip():
                    continue
                try:
                    confidence = float(row.get("conf", "-1"))
                    x1, y1 = int(row["left"]), int(row["top"])
                    x2, y2 = x1 + int(row["width"]), y1 + int(row["height"])
                except (TypeError, ValueError, KeyError):
                    continue
                if confidence >= OCR_TYPOGRAPHY_MIN_CONFIDENCE and x2 > x1 and y2 > y1:
                    frame_boxes.append((x1, y1, x2, y2, (row.get("text") or "").strip()))
            for i, first in enumerate(frame_boxes):
                for second in frame_boxes[i + 1:]:
                    # OCR sometimes emits overlapping boxes for adjacent CJK
                    # glyphs on the same baseline (one merged token plus a
                    # second partial token). That is not a text collision.
                    first_center_y = (first[1] + first[3]) / 2
                    second_center_y = (second[1] + second[3]) / 2
                    min_height = min(first[3] - first[1], second[3] - second[1])
                    if abs(first_center_y - second_center_y) <= min_height * 0.35:
                        continue
                    iw = max(0, min(first[2], second[2]) - max(first[0], second[0]))
                    ih = max(0, min(first[3], second[3]) - max(first[1], second[1]))
                    intersection = iw * ih
                    smaller = min((first[2]-first[0])*(first[3]-first[1]),
                                  (second[2]-second[0])*(second[3]-second[1]))
                    if smaller and intersection / smaller >= 0.35:
                        severe_overlaps.append({
                            "frame_index": frame_index,
                            "first_text": first[4], "second_text": second[4],
                            "overlap_ratio": round(intersection / smaller, 3),
                        })
        result["ocr_severe_overlap_count"] = len(severe_overlaps)
        result["ocr_severe_overlaps"] = severe_overlaps[:20]
        result["ocr_text_items"] = text_items
        is_layout_slide = str(media_role or "native").lower() in {
            "native", "chart", "notebooklm",
        }
        if boxes:
            left = min(box[0] for box in boxes)
            top = min(box[1] for box in boxes)
            right = max(box[2] for box in boxes)
            bottom = max(box[3] for box in boxes)
            observed_bbox = {
                "left": left, "top": top, "right": right, "bottom": bottom,
                "width": right - left, "height": bottom - top,
            }
            result["ocr_observed_bbox"] = observed_bbox
            result["ocr_confidence_mean"] = round(sum(confidences) / len(confidences), 2)
            if is_layout_slide:
                result["text_bbox"] = observed_bbox
                result["text_occupied_bbox_ratio"] = round(
                    ((right - left) * (bottom - top)) / float(width * height), 5
                )
                result["text_bottom_ratio"] = round(bottom / float(height), 4)
                result["minimum_glyph_height_px_estimate"] = min(heights) if heights else None
                result["median_glyph_height_px_estimate"] = sorted(heights)[len(heights) // 2] if heights else None
                result["small_text_count"] = sum(1 for value in heights if value < 18)
                # A single weak OCR token is not enough to prove clipping.
                # Hard-fail only on high-confidence, meaningful text at an edge;
                # retain every raw OCR item above for post-render diagnosis.
                result["edge_risk"] = any(
                    box[0] < 12 or box[1] < 12
                    or box[2] > width - 12 or box[3] > height - 12
                    for box in edge_boxes
                )
                result["subtitle_safe_zone_overlap"] = bottom > int(height * 0.80)
        if not boxes and is_layout_slide:
            result["warnings"].append("native_slide_text_not_detected")
        if result["edge_risk"]:
            result["warnings"].append("text_near_frame_edge")
        if result["subtitle_safe_zone_overlap"]:
            result["warnings"].append("text_overlaps_bottom_subtitle_safe_zone")
        if result["small_text_count"]:
            result["warnings"].append("small_text_detected")
        # Tiny text was previously warning-only, so unreadable slides could pass.
        result["small_text_failure"] = (
            is_layout_slide and (
                result["small_text_count"] >= 2
                or (
                    result["minimum_glyph_height_px_estimate"] is not None
                    and result["minimum_glyph_height_px_estimate"] < 12
                    and len(boxes) >= 4
                )
            )
        )
        if result["small_text_failure"]:
            result["warnings"].append("unreadable_small_text")
        result["overlap_failure"] = is_layout_slide and bool(severe_overlaps)
        if result["overlap_failure"]:
            result["warnings"].append("ocr_text_overlap")
        result["passed"] = (
            bool(boxes) if is_layout_slide else True
        ) and not result["edge_risk"] and not result["subtitle_safe_zone_overlap"] and not result["small_text_failure"] and not result["overlap_failure"]
        return result
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        result["warnings"].append("pixel_audit_unavailable:" + type(error).__name__)
        return result
