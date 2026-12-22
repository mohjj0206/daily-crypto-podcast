"""Post-render, cross-modal quality audit for completed programme outputs.

Technical MP4 validity and editorial quality are deliberately separate:
a valid MP4 can still carry subtitle, narration, slide or timeline defects.
"""
from __future__ import annotations

import difflib
import os
import re


def _plain_text(value):
    text = str(value or "")
    text = re.sub(r"\{[^}]*\}", "", text)
    text = re.sub(r"\[[^\]]*\]", "", text)
    text = re.sub(r"【[^】]*】", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("\\N", " ").replace("\\n", " ")
    text = re.sub(r"\s+", "", text).lower()
    return re.sub(r"[^0-9a-z\u3400-\u9fff]", "", text)


def _tokens(value):
    text = _plain_text(value)
    tokens = set(re.findall(r"[a-z0-9]+", text))
    cjk = re.findall(r"[\u3400-\u9fff]", text)
    tokens.update(cjk[index] + cjk[index + 1] for index in range(len(cjk) - 1))
    return tokens


def _text_match(expected, actual):
    left, right = _plain_text(expected), _plain_text(actual)
    if not left or not right:
        return {"ratio": 0.0, "expected_chars": len(left), "actual_chars": len(right)}
    return {
        "ratio": round(difflib.SequenceMatcher(None, left, right, autojunk=False).ratio(), 4),
        "expected_chars": len(left),
        "actual_chars": len(right),
    }


def _overlap_seconds(start, end, intervals):
    pieces = []
    ids = []
    for index, item in enumerate(intervals or [], 1):
        try:
            left = float(item.get("start_seconds", item.get("start")))
            right = float(item.get("end_seconds", item.get("end")))
        except (AttributeError, TypeError, ValueError):
            try:
                left, right = float(item[0]), float(item[1])
            except (TypeError, ValueError, IndexError):
                continue
        a, b = max(start, left), min(end, right)
        if b > a:
            pieces.append((a, b))
            ids.append(item.get("segment", item.get("page", index)) if isinstance(item, dict) else index)
    pieces.sort()
    total = 0.0
    cursor = None
    for left, right in pieces:
        if cursor is None or left > cursor:
            total += right - left
            cursor = right
        elif right > cursor:
            total += right - cursor
            cursor = right
    return total, ids


def check_ending_cta(manifest):
    """Verify the episode actually ends with an outro and a subscribe CTA.

    Evidence comes from the render manifest's ``extra.ending`` block (outro
    duration, closing chapter, outro CTA text). Missing evidence is reported
    as not_checked with a manual-review instruction, never as a pass: the
    transcript has no SLIDE_11 or ending marker, so the outro frame is the
    only programmatic proof that a closing CTA exists.
    """
    manifest = manifest if isinstance(manifest, dict) else {}
    extra = manifest.get("extra") or {}
    ending = extra.get("ending") or {}
    outro_seconds = ending.get("outro_duration_seconds")
    closing_chapter = str(ending.get("closing_chapter") or "").strip()
    cta = str(ending.get("outro_cta") or "")
    missing = []
    try:
        outro_ok = outro_seconds is not None and float(outro_seconds) > 0
    except (TypeError, ValueError):
        outro_ok = False
    if not outro_ok:
        missing.append("outro_duration_seconds")
    if not closing_chapter:
        missing.append("closing_chapter")
    if "訂閱" not in cta:
        missing.append("outro_cta_subscribe")
    if missing:
        return {
            "status": "not_checked",
            "missing": missing,
            "reason": "缺少結尾證據，需人工確認結尾卡與訂閱 CTA 再發布",
            "manual_review": "確認結尾有片尾互動卡與「按讚、訂閱、開啟小鈴鐺」文案",
        }
    return {
        "status": "passed",
        "outro_duration_seconds": float(outro_seconds),
        "closing_chapter": closing_chapter,
        "outro_cta": cta,
    }


def audit_production_quality(manifest, output_validation, *, subtitle_text_threshold=None,
                             slide_relevance_threshold=None, timing_tolerance=None,
                             broll_coverage_threshold=None,
                             media_path=None, enable_asr=None):
    """Audit transcript/subtitles, speech/slide mapping and rendered output timing.

    Semantic slide relevance is a lexical screening heuristic, not proof of meaning.
    Rendered-frame/scene checks remain separately sourced from media.visual_qa.
    """
    manifest = manifest if isinstance(manifest, dict) else {}
    output = output_validation if isinstance(output_validation, dict) else {}
    from media.production_profiles import resolve_production_qa_profile
    qa_profile = resolve_production_qa_profile(manifest.get("pipeline"))
    qa_thresholds = qa_profile["thresholds"]
    subtitle_text_threshold = (
        qa_thresholds["subtitle_text_threshold"]
        if subtitle_text_threshold is None else float(subtitle_text_threshold)
    )
    slide_relevance_threshold = (
        qa_thresholds["slide_relevance_threshold"]
        if slide_relevance_threshold is None else float(slide_relevance_threshold)
    )
    timing_tolerance = (
        qa_thresholds["timing_tolerance"]
        if timing_tolerance is None else float(timing_tolerance)
    )
    broll_coverage_threshold = (
        qa_thresholds.get("broll_min_coverage_ratio", 0.30)
        if broll_coverage_threshold is None else float(broll_coverage_threshold)
    )
    broll_coverage_threshold = max(0.0, min(1.0, float(broll_coverage_threshold)))
    extra = manifest.get("extra") or {}
    narration = extra.get("narration_segments") or []
    subtitles = manifest.get("subtitle_timeline") or extra.get("subtitle_timeline") or []
    visuals = manifest.get("visual_timeline") or []
    findings = []
    dimensions = {}

    def finding(code, message, details=None):
        findings.append({"code": code, "message": message, "details": details or {}})

    # 0. Validate the timeline structures themselves, not only their aggregate
    # overlap with speech. This exposes internal slide gaps/overlaps and subtitle
    # event gaps/overlaps in the same post-render report.
    from media.broll_policy import (
        analyze_visual_timeline,
        analyze_subtitle_timeline,
        normalize_visual_timeline,
    )
    if visuals:
        visual_integrity = analyze_visual_timeline(normalize_visual_timeline(visuals))
        dimensions["visual_timeline_integrity"] = {
            "status": "warning" if visual_integrity["warning_count"] else "passed",
            "warning_count": visual_integrity["warning_count"],
            "warnings": visual_integrity["warnings"],
            "method": "ordered interval continuity, overlap and duration consistency",
        }
        for item in visual_integrity["warnings"]:
            finding(item.get("code", "visual_timeline_integrity"),
                    item.get("message", "視覺時間軸完整性需要檢查"), item)
    else:
        dimensions["visual_timeline_integrity"] = {
            "status": "not_checked", "reason": "缺少視覺時間軸"
        }

    if narration and subtitles:
        narration_starts, narration_ends = [], []
        for item in narration:
            if not isinstance(item, dict):
                continue
            try:
                narration_starts.append(float(item.get("start_seconds", item.get("start"))))
                narration_ends.append(float(item.get("end_seconds", item.get("end"))))
            except (TypeError, ValueError):
                continue
        if narration_starts and narration_ends:
            subtitle_integrity = analyze_subtitle_timeline(
                subtitles,
                narration_start=min(narration_starts),
                narration_end=max(narration_ends),
            )
            dimensions["subtitle_timeline_integrity"] = {
                "status": "warning" if subtitle_integrity["warning_count"] else "passed",
                "warning_count": subtitle_integrity["warning_count"],
                "coverage_ratio": subtitle_integrity["coverage_ratio"],
                "covered_seconds": subtitle_integrity["covered_seconds"],
                "uncovered_seconds": subtitle_integrity["uncovered_seconds"],
                "warnings": subtitle_integrity["warnings"],
                "method": "subtitle event bounds, overlap and clipped narration-window coverage",
            }
            for item in subtitle_integrity["warnings"]:
                finding(item.get("code", "subtitle_timeline_integrity"),
                        item.get("message", "字幕事件時間軸需要檢查"), item)
        else:
            dimensions["subtitle_timeline_integrity"] = {
                "status": "not_checked", "reason": "旁白時間戳無效"
            }
    else:
        dimensions["subtitle_timeline_integrity"] = {
            "status": "not_checked", "reason": "缺少旁白或字幕時間事件"
        }

    from media.broll_policy import (
        analyze_visual_asset_diversity, analyze_visual_motion_diversity,
        analyze_visual_effect_coverage,
    )
    asset_diversity = analyze_visual_asset_diversity(visuals)
    motion_diversity = analyze_visual_motion_diversity(visuals)
    dimensions["visual_asset_diversity"] = {
        "status": (
            "warning" if asset_diversity["status"] == "warning"
            else "passed" if asset_diversity["status"] == "ok"
            else "not_checked"
        ),
        "asset_reference_count": asset_diversity["asset_reference_count"],
        "unique_asset_count": asset_diversity["unique_asset_count"],
        "reused_asset_count": asset_diversity["reused_asset_count"],
        "reuse_ratio": asset_diversity["reuse_ratio"],
        "warnings": asset_diversity["warnings"],
        "method": "unique source asset IDs assigned per visual scene",
    }
    for item in asset_diversity["warnings"]:
        finding(item.get("code", "visual_asset_diversity"),
                item.get("message", "視覺素材重複率需要檢查"), item)

    dimensions["visual_motion_diversity"] = {
        "status": (
            "warning" if motion_diversity["status"] == "warning"
            else "passed" if motion_diversity["status"] == "passed"
            else "not_checked"
        ),
        "motion_counts": motion_diversity["motion_counts"],
        "transition_counts": motion_diversity["transition_counts"],
        "motion_scene_count": motion_diversity["motion_scene_count"],
        "transition_scene_count": motion_diversity["transition_scene_count"],
        "animated_transition_scene_count": motion_diversity["animated_transition_scene_count"],
        "unique_motion_count": motion_diversity["unique_motion_count"],
        "unique_transition_count": motion_diversity["unique_transition_count"],
        "warnings": motion_diversity["warnings"],
        "method": "scene-level camera-motion and animated-transition distribution",
    }
    for item in motion_diversity["warnings"]:
        finding(item.get("code", "visual_motion_diversity"),
                item.get("message", "鏡頭運動／轉場分布需要檢查"), item)

    # Layout diversity is measured from the actual rendered visual timeline,
    # not merely from the model's requested slide plan.
    layout_names = [
        str(item.get("layout_type") or item.get("layout") or "").strip()
        for item in visuals if isinstance(item, dict)
    ]
    layout_names = [name for name in layout_names if name]
    layout_counts = {}
    for name in layout_names:
        layout_counts[name] = layout_counts.get(name, 0) + 1
    adjacent_repeats = sum(
        1 for previous, current in zip(layout_names, layout_names[1:])
        if previous == current
    )
    adjacent_repeat_ratio = (
        round(adjacent_repeats / max(1, len(layout_names) - 1), 4)
        if len(layout_names) > 1 else 0.0
    )
    layout_diversity_warning = (
        len(layout_names) >= 5
        and (len(set(layout_names)) < 3 or adjacent_repeat_ratio >= 0.60)
    )
    layout_warnings = []
    if layout_diversity_warning:
        layout_warnings.append({
            "code": "visual_layout_repetition",
            "message": "簡報版型種類不足或連續重複，整集視覺節奏可能過於單調",
            "unique_layout_count": len(set(layout_names)),
            "adjacent_repeat_ratio": adjacent_repeat_ratio,
        })
        finding("visual_layout_repetition", layout_warnings[0]["message"], layout_warnings[0])
    dimensions["visual_layout_diversity"] = {
        "status": (
            "warning" if layout_diversity_warning
            else "passed" if len(layout_names) >= 5
            else "not_checked"
        ),
        "layout_counts": layout_counts,
        "layout_scene_count": len(layout_names),
        "unique_layout_count": len(set(layout_names)),
        "adjacent_repeat_count": adjacent_repeats,
        "adjacent_repeat_ratio": adjacent_repeat_ratio,
        "warnings": layout_warnings,
        "method": "actual scene layout metadata; minimum five scenes before scoring",
    }

    # B-roll must be measured by timeline seconds, not search-event counts.
    # Native charts are intentional primary visuals and are excluded from the
    # footage coverage denominator. Missing source evidence stays not_checked.
    broll_scene_rows = []
    external_seconds = native_seconds = eligible_seconds = 0.0
    video_seconds = image_seconds = 0.0
    media_breakdown_available = True
    for index, visual in enumerate(visuals, 1):
        if not isinstance(visual, dict):
            continue
        visual_type = str(visual.get("visual_type") or "").strip().lower()
        if visual_type in {"chart", "native"}:
            continue
        has_source_evidence = any(
            key in visual for key in (
                "source", "pixabay_seconds", "pixabay_video_seconds",
                "pixabay_image_seconds", "native_fallback_seconds",
            )
        )
        if not has_source_evidence and visual_type not in {"broll", "photo", "infographic"}:
            continue
        try:
            duration = float(visual.get("duration_seconds"))
        except (TypeError, ValueError):
            try:
                duration = float(visual.get("end_seconds", visual.get("end"))) - float(
                    visual.get("start_seconds", visual.get("start"))
                )
            except (TypeError, ValueError):
                continue
        if duration <= 0:
            continue
        source = str(visual.get("source") or "").strip().lower()
        has_video_breakdown = visual.get("pixabay_video_seconds") is not None
        has_image_breakdown = visual.get("pixabay_image_seconds") is not None
        try:
            video = max(0.0, float(visual.get("pixabay_video_seconds") or 0.0))
            image = max(0.0, float(visual.get("pixabay_image_seconds") or 0.0))
        except (TypeError, ValueError):
            video = image = 0.0
        try:
            external = max(0.0, float(visual.get("pixabay_seconds")))
        except (TypeError, ValueError):
            external = video + image if has_video_breakdown or has_image_breakdown else (
                duration if source and source not in {"native", "native_fallback", "fallback"} else 0.0
            )
        external = min(duration, external)
        # Native-only scenes do not need a media-type breakdown. Every scene
        # with external footage must report both video and image seconds before
        # the aggregate split can be considered complete.
        media_breakdown_available = media_breakdown_available and (
            external <= 0 or (has_video_breakdown and has_image_breakdown)
        )
        try:
            native = max(0.0, float(visual.get("native_fallback_seconds")))
        except (TypeError, ValueError):
            native = max(0.0, duration - external)
        native = min(max(0.0, duration - external), native)
        video = min(external, video)
        image = min(max(0.0, external - video), image)
        eligible_seconds += duration
        external_seconds += external
        native_seconds += native
        video_seconds += video
        image_seconds += image
        broll_scene_rows.append({
            "scene": visual.get("segment", visual.get("slide", visual.get("page", index))),
            "duration_seconds": round(duration, 3),
            "external_visual_seconds": round(external, 3),
            "native_fallback_seconds": round(native, 3),
            "source": visual.get("source") or ("Pixabay" if external > 0 else "native_fallback"),
            "query": str(visual.get("query") or "")[:240],
        })
    broll_ratio = external_seconds / eligible_seconds if eligible_seconds > 0 else 0.0
    broll_covered_scenes = sum(
        1 for item in broll_scene_rows if item["external_visual_seconds"] > 0
    )
    if len(broll_scene_rows) >= 3 and eligible_seconds > 0:
        broll_status = "warning" if broll_ratio < broll_coverage_threshold else "passed"
    else:
        broll_status = "not_checked"
    dimensions["visual_source_mix"] = {
        "status": broll_status,
        "eligible_scene_count": len(broll_scene_rows),
        "covered_scene_count": broll_covered_scenes,
        "eligible_duration_seconds": round(eligible_seconds, 3),
        "external_visual_seconds": round(external_seconds, 3),
        "native_fallback_seconds": round(native_seconds, 3),
        "external_coverage_ratio": round(broll_ratio, 4),
        "minimum_external_coverage_ratio": broll_coverage_threshold,
        "video_seconds": round(video_seconds, 3) if media_breakdown_available else None,
        "image_seconds": round(image_seconds, 3) if media_breakdown_available else None,
        "media_type_breakdown_available": media_breakdown_available,
        "scenes": broll_scene_rows,
        "method": "duration-weighted Pixabay/external visual coverage; native charts excluded; search attempts are not counted as coverage",
    }
    if broll_status == "warning":
        finding(
            "broll_external_coverage_low",
            "實際外部影片／照片覆蓋率低於目標；請優先檢查搜尋詞、素材篩選與原生背景替代比例",
            dimensions["visual_source_mix"],
        )

    effect_coverage = analyze_visual_effect_coverage(visuals)
    dimensions["visual_effect_coverage"] = {
        **effect_coverage,
        "status": (
            "passed" if effect_coverage["status"] == "ok"
            else "partial" if effect_coverage["status"] == "partial"
            else "not_checked"
        ),
        "method": "resolved per-scene camera motion and entrance transition metadata",
    }
    if effect_coverage["status"] == "partial":
        finding(
            "visual_effect_metadata_incomplete",
            "部分簡報場景缺少有效的運鏡或轉場記錄，無法完整驗收實際套用的視覺效果",
            effect_coverage,
        )

    # 1. Actual MP4 duration versus the authored visual timeline.
    try:
        actual_duration = float(output.get("duration_seconds"))
    except (TypeError, ValueError):
        actual_duration = 0.0
    if actual_duration > 0 and visuals:
        starts, ends = [], []
        for item in visuals:
            try:
                starts.append(float(item.get("start_seconds", item.get("start", 0.0))))
                ends.append(float(item.get("end_seconds", item.get("end", 0.0))))
            except (TypeError, ValueError):
                continue
        timeline_start = min(starts) if starts else 0.0
        timeline_end = max(ends) if ends else 0.0
        overflow = max(0.0, timeline_end - actual_duration)
        dimensions["video_timeline"] = {
            "status": "warning" if timeline_start < -timing_tolerance or overflow > timing_tolerance else "passed",
            "actual_video_seconds": round(actual_duration, 3),
            "visual_start_seconds": round(timeline_start, 3),
            "visual_end_seconds": round(timeline_end, 3),
            "trailing_seconds": round(max(0.0, actual_duration - timeline_end), 3),
            "timeline_segment_count": len(visuals),
            "interpretation": "片頭片尾可能是刻意留白；只對負起點或超出成片的時間軸發出警告",
        }
        if dimensions["video_timeline"]["status"] == "warning":
            finding("visual_timeline_outside_video", "簡報／視覺時間軸超出成片範圍或出現負起點",
                    dimensions["video_timeline"])
    else:
        dimensions["video_timeline"] = {"status": "not_checked", "reason": "缺少成片時長或視覺時間軸"}

    # 2. Every TTS segment should have corresponding visual and subtitle coverage.
    if narration:
        from media.broll_policy import build_narration_visual_alignment
        alignment = build_narration_visual_alignment(
            narration, visuals, subtitles, coverage_tolerance=0.95
        )
        dimensions["narration_timing_alignment"] = {
            "status": "passed" if alignment["status"] == "ok" else "warning",
            "narration_segment_count": alignment["narration_segment_count"],
            "visual_coverage_ratio": alignment["visual_coverage_ratio"],
            "subtitle_coverage_ratio": alignment["subtitle_coverage_ratio"],
            "warnings": alignment["warnings"],
            "segments": alignment["segments"],
        }
        for item in alignment["warnings"]:
            finding(item.get("code", "narration_alignment"),
                    item.get("message", "旁白時間軸對齊需要檢查"),
                    {k: item.get(k) for k in ("segment", "coverage_ratio") if item.get(k) is not None})
    else:
        dimensions["narration_timing_alignment"] = {
            "status": "not_checked", "reason": "manifest 缺少實際 TTS 逐句時間資料"
        }

    # 3. Compare actual TTS text with the concatenated subtitle event text.
    if narration and subtitles:
        spoken_text = " ".join(str(item.get("text") or "") for item in narration if isinstance(item, dict))
        caption_text = " ".join(
            str(item.get("text") or "") if isinstance(item, dict)
            else str(item[2]) if isinstance(item, (list, tuple)) and len(item) > 2 else ""
            for item in subtitles
        )
        comparison = _text_match(spoken_text, caption_text)
        comparison["threshold"] = float(subtitle_text_threshold)
        comparison["status"] = "passed" if comparison["ratio"] >= subtitle_text_threshold else "warning"
        dimensions["narration_subtitle_content"] = comparison
        if comparison["status"] == "warning":
            finding("subtitle_text_mismatch", "字幕文字與實際 TTS 口播文字差異偏大",
                    comparison)
    else:
        dimensions["narration_subtitle_content"] = {
            "status": "not_checked", "reason": "缺少 TTS 文字或字幕文字事件"
        }

    # 4. Check whether each slide/card contains text related to the utterances
    # occurring during that slide. This is a conservative lexical signal only.
    slide_rows = []
    for index, visual in enumerate(visuals, 1):
        slide_text = " ".join(str(visual.get(key) or "") for key in (
            "slide_text", "body", "title", "overlay_text", "headline", "myth", "truth"
        ))
        if not _plain_text(slide_text):
            continue
        try:
            start = float(visual.get("start_seconds", visual.get("start", 0.0)))
            end = float(visual.get("end_seconds", visual.get("end", 0.0)))
        except (TypeError, ValueError):
            continue
        utterances = []
        for segment in narration:
            if not isinstance(segment, dict):
                continue
            try:
                left = float(segment.get("start_seconds", segment.get("start")))
                right = float(segment.get("end_seconds", segment.get("end")))
            except (TypeError, ValueError):
                continue
            if min(end, right) > max(start, left):
                utterances.append(str(segment.get("text") or ""))
        if not utterances:
            continue
        speech_tokens, slide_tokens = _tokens(" ".join(utterances)), _tokens(slide_text)
        ratio = len(speech_tokens & slide_tokens) / float(len(speech_tokens)) if speech_tokens else 0.0
        row = {
            "segment": visual.get("segment", visual.get("slide", index)),
            "start_seconds": round(start, 3),
            "end_seconds": round(end, 3),
            "speech_token_count": len(speech_tokens),
            "matched_token_count": len(speech_tokens & slide_tokens),
            "relevance_ratio": round(ratio, 4),
            "method": "CJK bigram + Latin token overlap; heuristic only",
        }
        slide_rows.append(row)
        if ratio < slide_relevance_threshold:
            finding("slide_content_low_overlap", "投影片文字與該時段口播的詞彙關聯偏低，請人工核對是否放錯頁或過度摘要",
                    row)
    dimensions["narration_slide_content"] = {
        "status": (
            "not_checked" if not narration or not slide_rows
            else "warning" if any(item["relevance_ratio"] < slide_relevance_threshold for item in slide_rows)
            else "passed"
        ),
        "checked_slide_count": len(slide_rows),
        "threshold": float(slide_relevance_threshold),
        "method": "僅作錯頁／無關文字的初篩，不能取代語意審稿或人工檢視",
        "slides": slide_rows,
    }
    if not narration or not slide_rows:
        dimensions["narration_slide_content"]["reason"] = "缺少投影片文字或 TTS 逐句時間資料"

    # 5. Rendered slide design evidence: typography, occupied area and topic alignment.
    # Occupancy is a review signal only because deliberate negative space can be valid.
    slide_layout_audits = [
        item for item in (extra.get("slide_layout_audit") or [])
        if isinstance(item, dict)
    ]
    expected_slide_audits = len(visuals)
    design_rows = []
    small_text_total = 0
    failed_layout_count = 0
    not_checked_layout_count = 0
    not_checked_layout_slides = []
    reveal_state_failure_count = 0
    occupancy_ratios = []
    topic_review_count = 0
    contract_only_audit_count = 0
    pixel_measured_audit_count = 0
    for item in slide_layout_audits:
        metadata = item.get("slide_metadata") or {}
        typography = item.get("typography") or {}
        occupancy = item.get("occupancy") or {}
        topic_alignment = item.get("topic_alignment") or {}
        geometry_only_methods = {
            "revideo_fixed_geometry_contract",
            "revideo_renderer_geometry_with_optional_ocr_diagnostics",
            "revideo_renderer_geometry_only",
        }
        geometry_only = item.get("audit_method") in geometry_only_methods
        if geometry_only:
            contract_only_audit_count += 1
        else:
            pixel_measured_audit_count += 1
        # Renderer-declared font sizes are authoritative, including geometry-only Revideo rows.
        small_text = int(typography.get("small_text_count") or 0)
        small_text_total += small_text
        state_audit = item.get("reveal_state_audit") or {}
        state_failed = int(state_audit.get("failed_state_count") or 0)
        reveal_state_failure_count += state_failed
        # 量測空殼守衛（Daily 第五輪驗收 run 49131675876）：layout_check 標
        # not_checked 的列是「沒量到」，不是「失敗」——不計入 failed_layout_count，
        # 但也不得被讀成通過；缺少 layout_check 欄位的舊列維持原行為（向後相容）。
        if item.get("layout_check") == "not_checked":
            not_checked_layout_count += 1
            not_checked_layout_slides.append(item.get("slide"))
        elif item.get("passed") is False or state_failed:
            failed_layout_count += 1
        ratio = occupancy.get("text_occupied_bbox_ratio")
        try:
            if ratio is not None:
                occupancy_ratios.append(float(ratio))
        except (TypeError, ValueError):
            pass
        if topic_alignment.get("status") == "review_topic_relevance":
            topic_review_count += 1
        design_rows.append({
            "slide": item.get("slide"),
            "title": str(metadata.get("title") or ""),
            "layout": str(metadata.get("effective_layout") or ""),
            "passed": item.get("passed"),
            "layout_check": item.get("layout_check"),
            "text_element_count": int(typography.get("text_element_count") or 0),
            "small_text_count": small_text,
            "minimum_body_font_size_px": typography.get("minimum_body_font_size_px"),
            "minimum_title_font_size_px": typography.get("minimum_title_font_size_px"),
            "text_occupied_bbox_ratio": ratio,
            "text_bottom_ratio": occupancy.get("text_bottom_ratio"),
            "text_bbox": occupancy.get("text_bbox"),
            "edge_risk": bool(occupancy.get("edge_risk")),
            "subtitle_safe_zone_overlap": bool(occupancy.get("subtitle_safe_zone_overlap")),
            "topic_alignment": topic_alignment.get("status") or "not_checked",
            "topic_overlap_estimate": topic_alignment.get("overlap_estimate"),
            "overflow_detail_count": len(item.get("overflowDetails") or []),
            "reveal_states_checked": int(state_audit.get("checked_state_count") or 0),
            "reveal_states_failed": state_failed,
        })
    missing_slide_audits = max(0, expected_slide_audits - len(slide_layout_audits))
    if not slide_layout_audits:
        design_status = "not_checked"
    elif failed_layout_count or small_text_total or missing_slide_audits:
        design_status = "warning"
    elif not_checked_layout_count:
        # 有投影片的版面完全沒被量到（layout_check=not_checked）：不得判 passed，
        # 「沒量到」不是「通過」——列為 warning，待補量測或補建模。
        design_status = "warning"
    elif contract_only_audit_count:
        # Geometry, typography thresholds and contrast panels are authoritative; OCR is disabled.
        design_status = "passed"
    else:
        design_status = "passed"
    dimensions["visual_design_readability"] = {
        "status": design_status,
        "expected_slide_count": expected_slide_audits,
        "audited_slide_count": len(slide_layout_audits),
        "missing_slide_audit_count": missing_slide_audits,
        "failed_layout_count": failed_layout_count,
        "not_checked_layout_count": not_checked_layout_count,
        "not_checked_layout_slides": not_checked_layout_slides,
        "contract_only_audit_count": contract_only_audit_count,
        "pixel_measured_audit_count": pixel_measured_audit_count,
        "reveal_state_failure_count": reveal_state_failure_count,
        "small_text_element_count": small_text_total,
        "topic_relevance_review_count": topic_review_count,
        "slides": design_rows,
        "method": "legacy HTML DOM metrics or Revideo renderer-declared text geometry, font-size thresholds, contrast panels and overflow checks; OCR disabled",
    }
    if design_status == "warning":
        finding(
            "visual_design_readability_warning",
            "逐頁簡報的字級、版面溢出或觀察紀錄有需要複核的項目",
            dimensions["visual_design_readability"],
        )
    if not_checked_layout_count:
        finding(
            "visual_design_readability_not_checked",
            "有 {} 張投影片的版面完全沒被量到（layout_check=not_checked，"
            "text_element_count=0），不得判為通過；需為該 media_role 補建模"
            "或以其他方式驗證：投影片 {}".format(
                not_checked_layout_count,
                ", ".join(str(slide) for slide in not_checked_layout_slides)),
            dimensions["visual_design_readability"],
        )
    # 像素 occupancy（第七輪）：bbox 自報常為 None（第六輪 visual_occupancy
    # 全程 not_checked），改以 visual_qa 的實幀 grid occupancy／空框分類
    # 為準；兩者都沒有才誠實標 not_checked，絕不假裝通過。
    pixel_occupancy = (
        (output.get("rendered_visual_qa") or {}).get("visual_occupancy") or {}
    )
    pixel_measured = pixel_occupancy.get("status") == "measured"
    empty_box_ratio = pixel_occupancy.get("empty_box_frame_ratio")
    dimensions["visual_occupancy"] = {
        "status": (
            "review" if pixel_measured and isinstance(empty_box_ratio, (int, float))
            and empty_box_ratio > 0.15
            else "passed" if pixel_measured
            else "not_checked" if not occupancy_ratios
            else "review" if any(value < 0.08 or value > 0.88 for value in occupancy_ratios)
            else "passed"
        ),
        "measurement": (
            "pixel_grid_occupancy" if pixel_measured
            else "text_bbox_contract" if occupancy_ratios else "none"
        ),
        "pixel": pixel_occupancy if pixel_measured else None,
        "empty_box_like_seconds_total": (
            (output.get("rendered_visual_qa") or {}).get("empty_box_like_seconds_total")
            if pixel_measured else None
        ),
        "slide_count": len(occupancy_ratios),
        "average_text_occupied_bbox_ratio": (
            round(sum(occupancy_ratios) / len(occupancy_ratios), 4)
            if occupancy_ratios else None
        ),
        "minimum_text_occupied_bbox_ratio": min(occupancy_ratios) if occupancy_ratios else None,
        "maximum_text_occupied_bbox_ratio": max(occupancy_ratios) if occupancy_ratios else None,
        "interpretation": "低覆蓋或高覆蓋僅列為版面複核訊號；不自動把刻意留白判定為缺陷",
    }
    if not pixel_measured and not occupancy_ratios:
        dimensions["visual_occupancy"]["reason"] = (
            "無像素 occupancy 量測且無 bbox 覆蓋率，標 not_checked 不當通過")
    actual_layouts = [
        str((item.get("slide_metadata") or {}).get("effective_layout") or "").strip()
        for item in slide_layout_audits
    ]
    actual_layouts = [value for value in actual_layouts if value]
    layout_source = "rendered per-slide layout audit, not only the planned timeline"
    if not actual_layouts:
        # SceneEngine 逐幕記錄實際 layout 於 visual_timeline（2026-12-22）；
        # 無 DOM slide_layout_audit 時以該紀錄為準，不再誤標 not_checked。
        actual_layouts = [
            str(item.get("layout_type") or item.get("layout") or "").strip()
            for item in visuals if isinstance(item, dict)
        ]
        actual_layouts = [value for value in actual_layouts if value]
        layout_source = "renderer-recorded per-scene layout in visual_timeline"
    if actual_layouts:
        actual_layout_counts = {}
        for value in actual_layouts:
            actual_layout_counts[value] = actual_layout_counts.get(value, 0) + 1
        actual_adjacent_repeats = sum(
            1 for previous, current in zip(actual_layouts, actual_layouts[1:])
            if previous == current
        )
        dimensions["rendered_layout_distribution"] = {
            "status": "passed",
            "layout_counts": actual_layout_counts,
            "unique_layout_count": len(actual_layout_counts),
            "adjacent_repeat_count": actual_adjacent_repeats,
            "source": layout_source,
        }
    else:
        dimensions["rendered_layout_distribution"] = {
            "status": "not_checked",
            "reason": "缺少逐頁實際採用版型紀錄",
        }

    # 6. Surface independent rendered-video diagnostics; absence is not a pass.
    frame = output.get("rendered_visual_qa") or {}
    scene = output.get("rendered_scene_relevance_qa") or {}
    frame_checked = frame.get("status") in ("ok", "warning")
    scene_attempted = int(scene.get("attempted") or 0)
    scene_accepted = int(scene.get("accepted") or 0)
    scene_rejected = int(scene.get("rejected") or 0)
    scene_unavailable = int(scene.get("unavailable") or 0)
    frame_status = "warning" if frame.get("status") == "warning" or frame.get("warning_count") else (
        "passed" if frame_checked else "not_checked"
    )
    # An attempted CLIP audit is not automatically a successful audit:
    # model/frame extraction failures must remain visible as incomplete evidence.
    if scene.get("status") == "not_applicable":
        # 該輸出依設計不跑 CLIP 場景相關性（如 daily main 全幅素材幕）：
        # 標 not_applicable，不與「該查沒查」混為一談。
        scene_status = "not_applicable"
    elif scene_rejected or scene.get("status") == "warning":
        scene_status = "warning"
    elif scene_attempted <= 0 or scene_accepted + scene_rejected + scene_unavailable <= 0:
        scene_status = "not_checked"
    elif scene_unavailable >= scene_attempted:
        scene_status = "not_checked"
    elif scene_unavailable > 0:
        scene_status = "partial"
    elif scene_accepted > 0:
        scene_status = "passed"
    else:
        scene_status = "not_checked"
    dimensions["rendered_visual_integrity"] = {
        "status": "warning" if frame_status == "warning" else frame_status,
        "frame_status": frame_status,
        "frame_warning_count": int(frame.get("warning_count") or 0),
    }
    dimensions["rendered_scene_relevance"] = {
        "status": scene_status,
        "attempted": scene_attempted,
        "accepted": scene_accepted,
        "rejected": scene_rejected,
        "unavailable": scene_unavailable,
        "method": scene.get("method") or "sampled rendered-frame semantic similarity",
    }
    if frame_status == "warning":
        finding("rendered_visual_integrity_warning", "成片影格抽查發現黑畫面、停格或其他視覺異常",
                dimensions["rendered_visual_integrity"])
    if scene_status == "warning":
        finding("rendered_scene_relevance_warning", "成片抽樣畫面與對應簡報主題的語意相關性不足",
                dimensions["rendered_scene_relevance"])
    if scene_rejected > 2:
        rejected_scenes = [
            scene_item for scene_item in (scene.get("scenes") or [])
            if isinstance(scene_item, dict) and scene_item.get("status") == "rejected"
        ]
        finding(
            "scene_relevance_rejected_over_limit",
            "同一支影片 B-roll 語意被拒超過 2 次；發布前須人工逐點複查每個被拒時間點，"
            "確認改用圖表特寫或換素材後再發布",
            {
                **dimensions["rendered_scene_relevance"],
                "rejected_count": scene_rejected,
                "rejected_timestamps_seconds": [
                    scene_item.get("timestamp_seconds")
                    for scene_item in rejected_scenes
                    if scene_item.get("timestamp_seconds") is not None
                ],
                "rejected_segments": [
                    scene_item.get("segment")
                    for scene_item in rejected_scenes
                    if scene_item.get("segment") is not None
                ],
            },
        )

    # 6b. Ending CTA: the transcript has no ending marker, so verify the
    # outro evidence recorded by the renderer instead of assuming a CTA.
    dimensions["ending_cta"] = check_ending_cta(manifest)
    if dimensions["ending_cta"]["status"] == "not_checked":
        finding("ending_cta_unverified", "結尾 CTA 未經證據確認，需人工檢查結尾卡再發布",
                dimensions["ending_cta"])

    # 6. Independently sample the final MP4 audio track with local ASR.
    if enable_asr is None:
        enable_asr = str(os.environ.get("ASR_AUDIT_ENABLED", "true")).strip().lower() not in {"0", "false", "no", "off"}
    if media_path and enable_asr and narration:
        try:
            from media.asr_audit import audit_final_audio
            asr_result = audit_final_audio(
                media_path, narration, duration_seconds=output.get("duration_seconds")
            )
        except Exception as error:
            asr_result = {"status": "not_checked", "reason": "asr_audit_error:" + type(error).__name__,
                          "samples": [], "findings": []}
    elif enable_asr is False:
        # 呼叫端依設計停用 ASR（如 Shorts）：not_applicable，非未查。
        asr_result = {"status": "not_applicable", "reason": "disabled_by_design",
                      "samples": [], "findings": []}
    else:
        asr_result = {"status": "not_checked", "reason": "disabled_or_missing_media_or_narration",
                      "samples": [], "findings": []}
    dimensions["final_audio_asr"] = {
        "status": asr_result.get("status", "not_checked"),
        "model": asr_result.get("model"),
        "sample_count": asr_result.get("sample_count", len(asr_result.get("samples") or [])),
        "requested_sample_count": asr_result.get("requested_sample_count"),
        "requested_sample_window_seconds": asr_result.get("requested_sample_window_seconds"),
        "sample_window_seconds": asr_result.get("sample_window_seconds", 0),
        "sampled_narration_seconds": asr_result.get("sampled_narration_seconds", 0),
        "narration_span_seconds": asr_result.get("narration_span_seconds", 0),
        "narration_duration_seconds": asr_result.get("narration_duration_seconds", 0),
        "sampled_narration_coverage_ratio": asr_result.get("sampled_narration_coverage_ratio", 0),
        "reason": asr_result.get("reason"),
        "similarity_threshold": asr_result.get("similarity_threshold"),
        "samples": asr_result.get("samples") or [],
    }
    for item in asr_result.get("findings") or []:
        finding(item.get("code", "final_audio_asr_mismatch"),
                item.get("message", "最終音軌 ASR 抽查需要人工核對"),
                item.get("details") or {})

    statuses = [item.get("status") for item in dimensions.values()]
    overall = "warning" if "warning" in statuses else (
        "partial" if any(status in ("not_checked", "partial") for status in statuses) else "passed"
    )
    return {
        "schema_version": 1,
        "qa_profile": qa_profile["name"],
        "qa_policy": {
            "warning_policy": qa_profile["warning_policy"],
            "missing_evidence_policy": qa_profile["missing_evidence_policy"],
        },
        "qa_thresholds": {
            "subtitle_text_threshold": float(subtitle_text_threshold),
            "slide_relevance_threshold": float(slide_relevance_threshold),
            "timing_tolerance": float(timing_tolerance),
            "broll_min_coverage_ratio": float(broll_coverage_threshold),
        },
        "status": overall,
        "checked_at_stage": "after_render_and_ffprobe",
        "technical_mp4_status": output.get("status", "unknown"),
        "dimension_count": len(dimensions),
        "passed_dimension_count": sum(value == "passed" for value in statuses),
        "warning_count": len(findings),
        "not_checked_dimensions": [key for key, value in dimensions.items() if value.get("status") == "not_checked"],
        "dimensions": dimensions,
        "findings": findings,
        "policy": "品質警告與未檢查項目不會被當成技術失敗；不得將未檢查誤標為通過。",
    }
