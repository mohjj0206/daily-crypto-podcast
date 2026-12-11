"""Deprecated OCR hook.

Revideo publishing no longer depends on OCR. Text correctness is checked from
renderer-owned geometry and deterministic typography contracts in
slide_layout_telemetry.py. This compatibility function intentionally performs
no frame sampling and never blocks rendering.
"""


def audit_revideo_pixels(video_path, duration_seconds, *, media_role="native",
                         width=1920, height=1080):
    return {
        "available": False,
        "enabled": False,
        "method": "disabled_ocr_geometry_contract_only",
        "sample_timestamp_seconds": None,
        "sample_timestamps_seconds": [],
        "ocr_word_count": 0,
        "ocr_metric_word_count": 0,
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
        "warnings": ["ocr_disabled_geometry_contract_is_authoritative"],
    }
