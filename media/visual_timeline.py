"""Pure cross-pipeline visual/subtitle timeline normalization and QA.

This module is deliberately independent of Pixabay providers, FFmpeg, browser
renderers and YouTube publishing. It accepts serialized timeline data only.
"""

def _unique_sources(source_assets):
    unique = []
    seen = set()
    for item in source_assets or []:
        source_url = str(item.get("source_url") or "").strip()
        asset_id = str(item.get("asset_id") or "").strip()
        key = source_url or (str(item.get("provider") or ""), asset_id)
        if key == ("", "") or key in seen:
            continue
        seen.add(key)
        unique.append(dict(item))
    return unique


def _safe_nonnegative_seconds(value):
    try:
        return round(max(0.0, float(value or 0.0)), 3)
    except (TypeError, ValueError):
        return 0.0


def normalize_visual_timeline(timeline):
    """將各節目既有時間軸轉成可跨節目比較的共同欄位。"""
    normalized = []
    cursor = 0.0
    for index, item in enumerate(timeline or [], 1):
        if not isinstance(item, dict):
            continue
        duration_value = (
            item.get("duration_seconds")
            or item.get("duration")
            or item.get("playback_seconds")
            or 0
        )
        try:
            duration = max(0.0, float(duration_value))
        except (TypeError, ValueError):
            duration = 0.0
        start_value = item.get("start_seconds", item.get("start"))
        try:
            # 保留原始負值，讓 QA 能偵測時間軸越界；不要在正規化階段掩蓋資料錯誤。
            start = float(start_value) if start_value is not None else cursor
        except (TypeError, ValueError):
            start = cursor
        end_value = item.get("end_seconds", item.get("end"))
        try:
            end = float(end_value) if end_value is not None else start + duration
        except (TypeError, ValueError):
            end = start + duration
        if duration <= 0 and end >= start:
            duration = end - start
        source = str(item.get("source") or "unknown")
        if source in ("native_motion_fallback", "native_fallback"):
            source = "native_fallback"
        asset_values = item.get("asset_ids") or []
        motion = str(item.get("motion") or "").strip().lower()
        transition = str(item.get("transition") or "").strip().lower()
        if isinstance(asset_values, str):
            asset_values = [asset_values]
        # Mini Story records the actual B-roll lead as playback_seconds.
        # Do not expand that interval to the full slide: the remainder is the
        # native-motion tail, and relevance QA must sample inside the real clip.
        pixabay_value = item.get("pixabay_seconds")
        if pixabay_value is None:
            pixabay_value = item.get(
                "playback_seconds",
                duration if source.lower() == "pixabay" else 0.0,
            )
        try:
            pixabay_seconds = min(duration, max(0.0, float(pixabay_value or 0.0)))
        except (TypeError, ValueError):
            pixabay_seconds = duration if source.lower() == "pixabay" else 0.0
        manual_visual_seconds = min(
            duration, _safe_nonnegative_seconds(item.get("manual_visual_asset_seconds"))
        )
        native_value = item.get("native_fallback_seconds")
        if native_value is None:
            native_value = max(0.0, duration - pixabay_seconds - manual_visual_seconds)
        try:
            native_seconds = min(duration, max(0.0, float(native_value or 0.0)))
        except (TypeError, ValueError):
            native_seconds = max(0.0, duration - pixabay_seconds - manual_visual_seconds)
        manual_asset_values = item.get("manual_visual_asset_ids") or []
        if isinstance(manual_asset_values, str):
            manual_asset_values = [manual_asset_values]
        manual_key_values = item.get("manual_visual_asset_keys") or manual_asset_values
        if isinstance(manual_key_values, str):
            manual_key_values = [manual_key_values]
        # Manual and automatically retrieved assets both contribute to visual
        # diversity, while their time coverage remains reported separately.
        asset_values = list(asset_values) + list(manual_key_values)
        normalized.append({
            "segment": item.get("segment", item.get("slide", index)),
            "start_seconds": round(start, 3),
            # 保留 end < start，否則品質分析器無法辨識無效區間。
            "end_seconds": round(end, 3),
            "duration_seconds": round(duration, 3),
            "orientation": item.get("orientation") or "unknown",
            "source": source,
            "query": item.get("query") or "",
            "title": item.get("title") or "",
            "slide_text": item.get("slide_text") or item.get("body") or "",
            "layout": item.get("layout") or "",
            "visual_type": item.get("visual_type") or "",
            "composition": item.get("composition") or "",
            "motion": item.get("motion") or "",
            "overlay_text": item.get("overlay_text") or "",
            "pixabay_seconds": round(pixabay_seconds, 3),
            "manual_visual_asset_seconds": round(manual_visual_seconds, 3),
            "manual_visual_asset_ids": [str(value).strip() for value in manual_asset_values if str(value).strip()],
            "manual_visual_asset_keys": [str(value).strip() for value in manual_key_values if str(value).strip()],
            "manual_visual_asset_count": max(0, int(item.get("manual_visual_asset_count") or len(manual_asset_values))),
            "pixabay_video_seconds": (
                _safe_nonnegative_seconds(item.get("pixabay_video_seconds"))
                if item.get("pixabay_video_seconds") is not None else None
            ),
            "pixabay_image_seconds": (
                _safe_nonnegative_seconds(item.get("pixabay_image_seconds"))
                if item.get("pixabay_image_seconds") is not None else None
            ),
            "native_fallback_seconds": round(native_seconds, 3),
            "asset_count": max(0, int(item.get("asset_count") or 0)),
            "clip_count": max(0, int(item.get("clip_count") or 0)),
            "asset_ids": [
                str(value).strip()
                for value in asset_values
                if str(value).strip()
            ],
            "source_asset_seconds": [
                {
                    "asset_id": str(source.get("asset_id") or ""),
                    "segment_seconds": round(
                        max(0.0, float(source.get("segment_seconds") or 0)), 3
                    ),
                    "asset_type": source.get("asset_type"),
                }
                for source in (item.get("source_asset_seconds") or [])
                if isinstance(source, dict) and str(source.get("asset_id") or "").strip()
            ],
            "motion": motion,
            "transition": transition,
        })
        cursor = max(cursor, start + duration, end)
    return normalized



def analyze_visual_timeline(
    visual_timeline,
    *,
    max_segment_seconds=None,
    gap_tolerance_seconds=0.25,
):
    """以非阻斷方式檢查視覺時間軸缺漏、間隙、重疊與過長片段。"""
    warnings = []
    previous_end = None
    try:
        tolerance = max(0.0, float(gap_tolerance_seconds))
    except (TypeError, ValueError):
        tolerance = 0.25
    try:
        max_duration = float(max_segment_seconds) if max_segment_seconds is not None else None
    except (TypeError, ValueError):
        max_duration = None

    for index, item in enumerate(visual_timeline or [], 1):
        start = float(item.get("start_seconds") or 0.0)
        end = float(item.get("end_seconds") or 0.0)
        duration = float(item.get("duration_seconds") or 0.0)
        segment = item.get("segment", index)
        if start < -tolerance:
            warnings.append({"code": "negative_start", "segment": segment,
                             "seconds": round(abs(start), 3),
                             "message": "片段開始時間早於影片起點"})
        if duration <= 0:
            warnings.append({"code": "non_positive_duration", "segment": segment,
                             "message": "片段長度為零或無效"})
        if end < start:
            warnings.append({"code": "end_before_start", "segment": segment,
                             "message": "片段結束時間早於開始時間"})
        if end >= start and duration > 0:
            measured_duration = end - start
            if abs(measured_duration - duration) > tolerance:
                warnings.append({
                    "code": "duration_mismatch",
                    "segment": segment,
                    "declared_seconds": round(duration, 3),
                    "range_seconds": round(measured_duration, 3),
                    "message": "片段宣告長度與開始／結束時間差不一致",
                })
        if previous_end is not None:
            delta = start - previous_end
            if delta > tolerance:
                warnings.append({"code": "timeline_gap", "segment": segment,
                                 "seconds": round(delta, 3),
                                 "message": "與前一片段之間存在時間缺口"})
            elif delta < -tolerance:
                warnings.append({"code": "timeline_overlap", "segment": segment,
                                 "seconds": round(abs(delta), 3),
                                 "message": "與前一片段的時間範圍重疊"})
        if max_duration is not None and max_duration > 0 and duration > max_duration:
            warnings.append({"code": "long_visual_segment", "segment": segment,
                             "seconds": round(duration, 3),
                             "threshold_seconds": round(max_duration, 3),
                             "message": "片段超過目前節目設定的停留時間門檻"})
        previous_end = max(previous_end or 0.0, end)
    return {"warning_count": len(warnings), "warnings": warnings,
            "status": "warning" if warnings else "ok"}


def analyze_subtitle_timeline(events, *, narration_start=0.0, narration_end=None, tolerance_seconds=0.25):
    """Check subtitle bounds, overlap and actual union coverage inside the narration window."""
    warnings, normalized = [], []
    try:
        start_limit = float(narration_start)
        end_limit = float(narration_end) if narration_end is not None else None
        tolerance = max(0.0, float(tolerance_seconds))
    except (TypeError, ValueError):
        start_limit, end_limit, tolerance = 0.0, None, 0.25

    for index, event in enumerate(events or [], 1):
        if isinstance(event, dict):
            start_value = event.get("start_seconds", event.get("start"))
            end_value = event.get("end_seconds", event.get("end"))
            label = event.get("segment", index)
        elif isinstance(event, (list, tuple)) and len(event) >= 2:
            start_value, end_value, label = event[0], event[1], index
        else:
            warnings.append({"code": "invalid_subtitle_event", "segment": index,
                             "message": "字幕事件格式無效"})
            continue
        try:
            start, end = float(start_value), float(end_value)
        except (TypeError, ValueError):
            warnings.append({"code": "invalid_subtitle_time", "segment": label,
                             "message": "字幕事件缺少有效起訖時間"})
            continue
        if end <= start:
            warnings.append({"code": "non_positive_subtitle_duration", "segment": label,
                             "message": "字幕結束時間必須晚於開始時間"})
            continue
        normalized.append({"segment": label, "start_seconds": round(start, 3),
                           "end_seconds": round(end, 3), "duration_seconds": round(end-start, 3)})

    normalized.sort(key=lambda item: (item["start_seconds"], item["end_seconds"]))
    previous_end = None
    for item in normalized:
        start, end = item["start_seconds"], item["end_seconds"]
        if start < start_limit - tolerance:
            warnings.append({"code": "subtitle_before_narration", "segment": item["segment"],
                             "seconds": round(start_limit-start, 3), "message": "字幕早於旁白區間"})
        if end_limit is not None and end > end_limit + tolerance:
            warnings.append({"code": "subtitle_after_narration", "segment": item["segment"],
                             "seconds": round(end-end_limit, 3), "message": "字幕超出旁白區間"})
        if previous_end is not None and start < previous_end - tolerance:
            warnings.append({"code": "subtitle_overlap", "segment": item["segment"],
                             "seconds": round(previous_end-start, 3), "message": "字幕事件時間互相重疊"})
        previous_end = max(previous_end or end, end)

    # Calculate coverage only inside the narration window. Events outside the
    # window remain visible as boundary warnings but cannot inflate coverage.
    window_end = end_limit if end_limit is not None else max(
        (item["end_seconds"] for item in normalized), default=start_limit
    )
    window = max(0.0, window_end - start_limit)
    clipped = []
    for item in normalized:
        left = max(start_limit, item["start_seconds"])
        right = min(window_end, item["end_seconds"])
        if right > left:
            clipped.append((left, right, item["segment"]))
    clipped.sort()
    covered_seconds = 0.0
    gaps = []
    cursor = start_limit
    for left, right, label in clipped:
        if left > cursor:
            gap = left - cursor
            if gap > tolerance:
                gaps.append({"start_seconds": round(cursor, 3),
                             "end_seconds": round(left, 3),
                             "duration_seconds": round(gap, 3)})
        if right > cursor:
            covered_seconds += right - max(cursor, left)
            cursor = right
    if cursor < window_end:
        gap = window_end - cursor
        if gap > tolerance:
            gaps.append({"start_seconds": round(cursor, 3),
                         "end_seconds": round(window_end, 3),
                         "duration_seconds": round(gap, 3)})
    if window > tolerance and not normalized:
        warnings.append({"code": "missing_subtitle_events", "message": "旁白區間內沒有字幕事件"})
    elif gaps:
        warnings.append({
            "code": "subtitle_coverage_gap",
            "uncovered_seconds": round(sum(item["duration_seconds"] for item in gaps), 3),
            "gap_count": len(gaps),
            "gaps": gaps[:50],
            "message": "旁白期間存在超過容許值的字幕空窗",
        })
    coverage = min(1.0, covered_seconds / window) if window > 0 else 0.0
    return {
        "event_count": len(normalized),
        "narration_start_seconds": round(start_limit, 3),
        "narration_end_seconds": round(window_end, 3) if end_limit is not None or normalized else None,
        "narration_window_seconds": round(window, 3),
        "covered_seconds": round(covered_seconds, 3),
        "uncovered_seconds": round(max(0.0, window-covered_seconds), 3),
        "coverage_ratio": round(coverage, 4),
        "warning_count": len(warnings),
        "warnings": warnings,
        "status": "warning" if warnings else "ok",
    }


def analyze_visual_asset_diversity(visual_timeline):
    """Detect the same B-roll asset being assigned to multiple visual scenes."""
    usage = {}
    reference_count = 0
    for index, item in enumerate(visual_timeline or [], 1):
        if not isinstance(item, dict):
            continue
        values = item.get("asset_ids") or []
        if isinstance(values, str):
            values = [values]
        segment = item.get("segment", item.get("slide", index))
        for asset_id in [str(value).strip() for value in values if str(value).strip()]:  # count duplicates, incl. same scene
            reference_count += 1
            usage.setdefault(asset_id, []).append(segment)
    reused = [
        {"asset_id": asset_id, "segments": segments, "reuse_count": len(segments) - 1}
        for asset_id, segments in sorted(usage.items())
        if len(segments) > 1
    ]
    warnings = [{
        "code": "visual_asset_reused_across_scenes",
        "asset_id": item["asset_id"],
        "segments": item["segments"],
        "reuse_count": item["reuse_count"],
        "message": "同一動態／圖片素材被分配到多個簡報場景，請確認是否造成視覺重複",
    } for item in reused]
    return {
        "status": "warning" if warnings else "ok" if reference_count else "not_checked",
        "asset_reference_count": reference_count,
        "unique_asset_count": len(usage),
        "reused_asset_count": len(reused),
        "reuse_ratio": round(sum(item["reuse_count"] for item in reused) / reference_count, 4)
            if reference_count else 0.0,
        "reused_assets": reused,
        "warning_count": len(warnings),
        "warnings": warnings,
    }


def analyze_visual_motion_diversity(visual_timeline, *, min_scenes=5, dominant_ratio=0.8):
    """Measure whether camera motion and animated entrances vary across scenes."""
    motion_counts, transition_counts = {}, {}
    for item in visual_timeline or []:
        if not isinstance(item, dict):
            continue
        motion = str(item.get("motion") or "").strip().lower()
        transition = str(item.get("transition") or "").strip().lower()
        if motion:
            motion_counts[motion] = motion_counts.get(motion, 0) + 1
        if transition:
            transition_counts[transition] = transition_counts.get(transition, 0) + 1

    warnings = []
    motion_total = sum(motion_counts.values())
    if motion_total >= max(2, int(min_scenes)):
        dominant_motion, motion_count = max(motion_counts.items(), key=lambda pair: pair[1])
        ratio = motion_count / float(motion_total)
        if ratio > float(dominant_ratio):
            warnings.append({
                "code": "visual_motion_repetition",
                "motion": dominant_motion,
                "count": motion_count,
                "scene_count": motion_total,
                "ratio": round(ratio, 4),
                "message": "多數簡報使用相同鏡頭運動，可能造成視覺節奏單調",
            })

    # A hard cut is neutral editing, not an animated transition that needs
    # variety. Only compare actual animated entrances (fade/dissolve/wipe).
    animated = {key: value for key, value in transition_counts.items() if key != "cut"}
    animated_total = sum(animated.values())
    if animated_total >= max(2, int(min_scenes)):
        dominant_transition, transition_count = max(animated.items(), key=lambda pair: pair[1])
        ratio = transition_count / float(animated_total)
        if ratio > float(dominant_ratio):
            warnings.append({
                "code": "visual_transition_repetition",
                "transition": dominant_transition,
                "count": transition_count,
                "scene_count": animated_total,
                "ratio": round(ratio, 4),
                "message": "動畫入場效果過度集中於同一種類，可能造成視覺節奏單調",
            })

    return {
        "status": "warning" if warnings else (
            "passed" if motion_counts or transition_counts else "not_checked"
        ),
        "motion_counts": dict(sorted(motion_counts.items())),
        "transition_counts": dict(sorted(transition_counts.items())),
        "motion_scene_count": motion_total,
        "transition_scene_count": sum(transition_counts.values()),
        "animated_transition_scene_count": animated_total,
        "unique_motion_count": len(motion_counts),
        "unique_transition_count": len(transition_counts),
        "warning_count": len(warnings),
        "warnings": warnings,
    }


def analyze_visual_effect_coverage(visual_timeline):
    """Report whether rendered-scene motion and entrance-transition choices are recorded."""
    valid_motion = {
        "slow_zoom_in", "slow_zoom_out", "pan_left", "pan_right",
        "pan_up", "pan_down", "parallax", "static",
    }
    valid_transition = {"fade", "dissolve", "wipe", "cut"}
    motion_counts, transition_counts = {}, {}
    missing_motion, missing_transition = [], []
    scenes = [item for item in (visual_timeline or []) if isinstance(item, dict)]
    for index, item in enumerate(scenes, 1):
        segment = item.get("segment", item.get("slide", index))
        motion = str(item.get("motion") or "").strip().lower()
        transition = str(item.get("transition") or "").strip().lower()
        if motion in valid_motion:
            motion_counts[motion] = motion_counts.get(motion, 0) + 1
        else:
            missing_motion.append(segment)
        if transition in valid_transition:
            transition_counts[transition] = transition_counts.get(transition, 0) + 1
        else:
            missing_transition.append(segment)
    evidence_count = sum(motion_counts.values()) + sum(transition_counts.values())
    if not scenes or not evidence_count:
        status = "not_checked"
    elif missing_motion or missing_transition:
        status = "partial"
    else:
        status = "ok"
    return {
        "status": status,
        "scene_count": len(scenes),
        "motion_covered_count": sum(motion_counts.values()),
        "transition_covered_count": sum(transition_counts.values()),
        "missing_motion_segments": missing_motion,
        "missing_transition_segments": missing_transition,
        "motion_counts": dict(sorted(motion_counts.items())),
        "transition_counts": dict(sorted(transition_counts.items())),
        "unique_motion_count": len(motion_counts),
        "unique_transition_count": len(transition_counts),
    }


def build_visual_timeline_summary(visual_timeline):
    """以共同時間軸欄位計算跨節目一致的視覺節奏指標。"""
    total_seconds = sum(item["duration_seconds"] for item in visual_timeline)
    pixabay_seconds = sum(
        item.get(
            "pixabay_seconds",
            item["duration_seconds"] if item["source"].lower() == "pixabay" else 0.0,
        )
        for item in visual_timeline
    )
    manual_visual_seconds = sum(item.get("manual_visual_asset_seconds", 0.0) for item in visual_timeline)
    native_fallback_seconds = sum(
        item.get(
            "native_fallback_seconds",
            item["duration_seconds"] if item["source"].lower() != "pixabay" else 0.0,
        )
        for item in visual_timeline
    )
    durations = [item["duration_seconds"] for item in visual_timeline]
    return {
        "segment_count": len(visual_timeline),
        "total_visual_seconds": round(total_seconds, 3),
        "pixabay_segment_seconds": round(pixabay_seconds, 3),
        "native_fallback_seconds": round(native_fallback_seconds, 3),
        "manual_visual_asset_seconds": round(manual_visual_seconds, 3),
        "pixabay_plus_manual_visual_seconds": round(pixabay_seconds + manual_visual_seconds, 3),
        "manual_visual_asset_time_coverage": round(manual_visual_seconds / total_seconds, 4) if total_seconds else 0.0,
        "pixabay_segment_time_coverage": round(
            pixabay_seconds / total_seconds, 4
        ) if total_seconds else 0.0,
        "native_fallback_time_coverage": round(
            native_fallback_seconds / total_seconds, 4
        ) if total_seconds else 0.0,
        "longest_segment_seconds": round(max(durations, default=0.0), 3),
        "timeline_complete": bool(visual_timeline) and all(
            item["duration_seconds"] > 0 for item in visual_timeline
        ),
        "asset_diversity": analyze_visual_asset_diversity(visual_timeline),
        "motion_diversity": analyze_visual_motion_diversity(visual_timeline),
        "effect_coverage": analyze_visual_effect_coverage(visual_timeline),
        "quality": analyze_visual_timeline(visual_timeline),
    }


def _interval_coverage(start, end, intervals):
    """Return union coverage seconds and indexes for intervals intersecting a range."""
    clipped = []
    indexes = []
    for index, item in enumerate(intervals or [], 1):
        try:
            if isinstance(item, dict):
                left = float(item.get("start_seconds", item.get("start")))
                right = float(item.get("end_seconds", item.get("end")))
            elif isinstance(item, (tuple, list)) and len(item) >= 2:
                left, right = float(item[0]), float(item[1])
            else:
                continue
        except (TypeError, ValueError):
            continue
        overlap_start = max(start, left)
        overlap_end = min(end, right)
        if overlap_end > overlap_start:
            clipped.append((overlap_start, overlap_end))
            indexes.append(
                item.get("segment", item.get("page", index))
                if isinstance(item, dict) else index
            )
    clipped.sort()
    covered = 0.0
    cursor_start = cursor_end = None
    for left, right in clipped:
        if cursor_start is None:
            cursor_start, cursor_end = left, right
        elif left <= cursor_end:
            cursor_end = max(cursor_end, right)
        else:
            covered += cursor_end - cursor_start
            cursor_start, cursor_end = left, right
    if cursor_start is not None:
        covered += cursor_end - cursor_start
    return covered, indexes


def build_narration_visual_alignment(
    narration_segments, visual_timeline, subtitle_timeline, *, coverage_tolerance=0.95
):
    """Map every synthesized utterance to its active visual scene and subtitle events.

    Uses real TTS segment intervals. A visual scene may cover several utterances and
    one utterance may span multiple scenes; overlap mapping is therefore many-to-many.
    """
    visuals = normalize_visual_timeline(visual_timeline or [])
    subtitles = list(subtitle_timeline or [])
    rows, warnings = [], []
    total_speech = 0.0
    visual_covered_total = 0.0
    subtitle_covered_total = 0.0
    tolerance = min(1.0, max(0.0, float(coverage_tolerance)))

    for index, segment in enumerate(narration_segments or [], 1):
        if not isinstance(segment, dict):
            warnings.append({"code": "invalid_narration_segment", "segment": index})
            continue
        try:
            start = float(segment.get("start_seconds", segment.get("start")))
            end = float(segment.get("end_seconds", segment.get("end")))
        except (TypeError, ValueError):
            warnings.append({"code": "invalid_narration_time", "segment": index})
            continue
        if end <= start:
            warnings.append({"code": "non_positive_narration_duration", "segment": index})
            continue
        duration = end - start
        visual_seconds, visual_ids = _interval_coverage(start, end, visuals)
        subtitle_seconds, subtitle_ids = _interval_coverage(start, end, subtitles)
        visual_ratio = min(1.0, visual_seconds / duration)
        subtitle_ratio = min(1.0, subtitle_seconds / duration)
        total_speech += duration
        visual_covered_total += visual_seconds
        subtitle_covered_total += subtitle_seconds
        row = {
            "segment": segment.get("segment", index),
            "speaker": segment.get("speaker") or segment.get("role") or "",
            "start_seconds": round(start, 3),
            "end_seconds": round(end, 3),
            "duration_seconds": round(duration, 3),
            "text": str(segment.get("text") or "")[:240],
            "visual_segment_ids": visual_ids,
            "subtitle_segment_ids": subtitle_ids,
            "visual_coverage_ratio": round(visual_ratio, 4),
            "subtitle_coverage_ratio": round(subtitle_ratio, 4),
        }
        rows.append(row)
        if visual_ratio < tolerance:
            warnings.append({
                "code": "narration_without_visual_coverage",
                "segment": row["segment"],
                "coverage_ratio": row["visual_coverage_ratio"],
                "message": "部分口播時間沒有對應的有效畫面場景",
            })
        if subtitle_ratio < tolerance:
            warnings.append({
                "code": "narration_without_subtitle_coverage",
                "segment": row["segment"],
                "coverage_ratio": row["subtitle_coverage_ratio"],
                "message": "部分口播時間沒有字幕事件覆蓋",
            })

    visual_ratio = visual_covered_total / total_speech if total_speech else 0.0
    subtitle_ratio = subtitle_covered_total / total_speech if total_speech else 0.0
    return {
        "schema_version": 1,
        "mapping_method": "tts_segment_interval_overlap",
        "narration_segment_count": len(rows),
        "visual_segment_count": len(visuals),
        "subtitle_event_count": len(subtitles),
        "total_narration_seconds": round(total_speech, 3),
        "visual_coverage_ratio": round(min(1.0, visual_ratio), 4),
        "subtitle_coverage_ratio": round(min(1.0, subtitle_ratio), 4),
        "mapped_segment_count": sum(bool(row["visual_segment_ids"] and row["subtitle_segment_ids"]) for row in rows),
        "warning_count": len(warnings),
        "warnings": warnings,
        "status": "warning" if warnings else "ok",
        "segments": rows,
    }


__all__ = ["_unique_sources","_safe_nonnegative_seconds","normalize_visual_timeline","analyze_visual_timeline","analyze_subtitle_timeline","analyze_visual_asset_diversity","analyze_visual_motion_diversity","analyze_visual_effect_coverage","build_visual_timeline_summary","_interval_coverage","build_narration_visual_alignment"]
