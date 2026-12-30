"""Shorts layout gate (Mo 2026-12-30 audit). Fail-closed checks for Shorts evidence."""
MIN_SCORE = 90
MAX_BLANK_RATIO = 0.35
MIN_SUBTITLE_PX = 48
MIN_VERBATIM = 0.70
BANNED_LAYOUTS = {"remotion_circle_avatar_blank", "static_circle_avatar"}

def check_shorts_evidence(ev: dict) -> list:
    errors = []
    if ev.get("self_score", 0) < MIN_SCORE:
        errors.append(f"self_score {ev.get('self_score')} < {MIN_SCORE}")
    if ev.get("layout") in BANNED_LAYOUTS:
        errors.append(f"banned layout {ev.get('layout')}: use grok_panel_stage or real-screenshot funnel")
    if ev.get("max_blank_ratio", 1) > MAX_BLANK_RATIO:
        errors.append(f"blank ratio {ev.get('max_blank_ratio')} > {MAX_BLANK_RATIO}")
    if ev.get("subtitle_px", 0) < MIN_SUBTITLE_PX:
        errors.append("subtitle too small")
    if ev.get("verbatim_coverage", 0) < MIN_VERBATIM:
        errors.append("subtitle verbatim coverage < 0.70")
    for k in ("first_frame_hook", "technique_data_match", "host_animated", "contact_sheet_checked"):
        if not ev.get(k):
            errors.append(f"missing {k}")
    return errors
