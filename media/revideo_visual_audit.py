"""Pixel-level OCR audit for Revideo scene MP4s.

This is a layout/readability screen, not semantic proof. OCR coordinates come
from an actual decoded frame; declared JSX geometry is reported separately.
"""
import csv
import io
import os
import subprocess
import tempfile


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
        "subtitle_safe_zone_overlap": False,
        "passed": None,
        "warnings": [],
    }
    if not os.path.isfile(video_path):
        result["warnings"].append("rendered_scene_missing")
        return result
    try:
        duration = max(0.0, float(duration_seconds or 0.0))
        # Audit a stable interior frame, not the final 80 ms. Revideo scenes
        # may still be transitioning or clipping an animated element at the
        # last frame; that transient must not decide whether the whole scene
        # is publishable. The frame is sampled at 50% of the actual duration.
        timestamp = max(0.0, duration * 0.5)
        result["sample_timestamp_seconds"] = round(timestamp, 3)
        with tempfile.TemporaryDirectory(prefix="revideo_pixel_audit_") as directory:
            frame = os.path.join(directory, "frame.png")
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
        rows = csv.DictReader(io.StringIO(completed.stdout), delimiter="\t")
        boxes, confidences, heights, text_items = [], [], [], []
        for row in rows:
            if row.get("level") != "5" or not (row.get("text") or "").strip():
                continue
            try:
                confidence = float(row.get("conf", "-1"))
                left, top = int(row["left"]), int(row["top"])
                box_width, box_height = int(row["width"]), int(row["height"])
            except (TypeError, ValueError, KeyError):
                continue
            if confidence < 0 or box_width <= 0 or box_height <= 0:
                continue
            boxes.append((left, top, left + box_width, top + box_height))
            confidences.append(confidence)
            heights.append(box_height)
            text_items.append({
                "text": (row.get("text") or "").strip(),
                "confidence": round(confidence, 2),
                "bbox": {
                    "left": left, "top": top,
                    "right": left + box_width, "bottom": top + box_height,
                    "width": box_width, "height": box_height,
                },
            })

        result["available"] = True
        result["ocr_word_count"] = len(boxes)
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
                result["minimum_glyph_height_px_estimate"] = min(heights)
                result["median_glyph_height_px_estimate"] = sorted(heights)[len(heights) // 2]
                result["small_text_count"] = sum(1 for value in heights if value < 18)
                result["edge_risk"] = any(
                    box[0] < 12 or box[1] < 12
                    or box[2] > width - 12 or box[3] > height - 12
                    for box in boxes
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
        result["passed"] = (
            bool(boxes) if is_layout_slide else True
        ) and not result["edge_risk"] and not result["subtitle_safe_zone_overlap"]
        return result
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        result["warnings"].append("pixel_audit_unavailable:" + type(error).__name__)
        return result
