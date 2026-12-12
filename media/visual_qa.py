"""Rendered-video frame sampling and non-blocking visual quality diagnostics."""

import math
import os
import subprocess
import tempfile


FRAME_WIDTH = 160
FRAME_HEIGHT = 90
FRAME_BYTES = FRAME_WIDTH * FRAME_HEIGHT * 3

# Each format keeps its own editorial rhythm. These are sampling cadences,
# not hard limits on how long an editorial slide may remain on screen.
VISUAL_QA_PROFILES = {
    "short": {"sample_interval_seconds": 1.5, "max_samples": 48, "still_run_warning_seconds": 4.5},
    "main": {"sample_interval_seconds": 3.0, "max_samples": 600, "still_run_warning_seconds": 15.0},
}


def _frame_luma_metrics(frame):
    values = []
    total = 0.0
    total_sq = 0.0
    for offset in range(0, len(frame), 3):
        red, green, blue = frame[offset], frame[offset + 1], frame[offset + 2]
        value = 0.2126 * red + 0.7152 * green + 0.0722 * blue
        values.append(value)
        total += value
        total_sq += value * value
    count = len(values) or 1
    mean = total / count
    variance = max(0.0, total_sq / count - mean * mean)
    return mean, math.sqrt(variance)


def analyze_frame_samples(frame_bytes, *, width=FRAME_WIDTH, height=FRAME_HEIGHT,
                          black_mean_threshold=None, black_std_threshold=None,
                          duplicate_difference_threshold=None, stall_ratio_threshold=None,
                          luma_average_floor=None, luma_minimum_floor=None,
                          sample_interval_seconds=6.0):
    """Analyze concatenated RGB24 frames using validated operator-configurable thresholds."""
    if any(value is None for value in (
        black_mean_threshold, black_std_threshold,
        duplicate_difference_threshold, stall_ratio_threshold,
        luma_average_floor, luma_minimum_floor,
    )):
        from scripts.production_rules import visual_qa_rules
        rules = visual_qa_rules()
        black_mean_threshold = rules["black_mean_threshold"] if black_mean_threshold is None else black_mean_threshold
        black_std_threshold = rules["black_std_threshold"] if black_std_threshold is None else black_std_threshold
        duplicate_difference_threshold = rules["duplicate_difference_threshold"] if duplicate_difference_threshold is None else duplicate_difference_threshold
        stall_ratio_threshold = rules["stall_ratio_threshold"] if stall_ratio_threshold is None else stall_ratio_threshold
        luma_average_floor = rules["luma_average_floor"] if luma_average_floor is None else luma_average_floor
        luma_minimum_floor = rules["luma_minimum_floor"] if luma_minimum_floor is None else luma_minimum_floor
    frame_size = int(width) * int(height) * 3
    if frame_size <= 0:
        raise ValueError("Frame dimensions must be positive.")
    frame_count = len(frame_bytes) // frame_size
    if frame_count == 0:
        return {
            "sample_count": 0, "black_frame_count": 0,
            "near_duplicate_pair_count": 0, "near_duplicate_ratio": 0.0,
            "average_luma": None, "minimum_luma": None,
            "average_frame_difference": None, "longest_still_run_samples": 0,
            "warning_count": 1,
            "warnings": [{"code": "no_frames_sampled", "message": "沒有取得可分析的影格"}],
            "status": "warning",
        }

    luma_means, black_indices, differences = [], [], []
    previous = None
    for index in range(frame_count):
        start = index * frame_size
        frame = frame_bytes[start:start + frame_size]
        mean, deviation = _frame_luma_metrics(frame)
        luma_means.append(mean)
        if mean < black_mean_threshold and deviation < black_std_threshold:
            black_indices.append(index)
        if previous is not None:
            diff = sum(abs(a - b) for a, b in zip(frame, previous)) / frame_size
            differences.append(diff)
        previous = frame

    duplicate_count = sum(
        1 for difference in differences
        if difference <= duplicate_difference_threshold
    )
    duplicate_ratio = duplicate_count / len(differences) if differences else 0.0
    longest_still_run = 0
    current_still_run = 0
    current_still_start = None
    longest_still_start = None
    still_runs = []
    for pair_index, difference in enumerate(differences):
        if difference <= duplicate_difference_threshold:
            if current_still_start is None:
                current_still_start = pair_index
            current_still_run += 1
            if current_still_run > longest_still_run:
                longest_still_run = current_still_run
                longest_still_start = current_still_start
        else:
            if current_still_run:
                still_runs.append((current_still_start, current_still_run))
            current_still_run = 0
            current_still_start = None
    if current_still_run:
        still_runs.append((current_still_start, current_still_run))
    interval = max(0.001, float(sample_interval_seconds or 6.0))
    still_run_list = [
        {
            "start_seconds": round(start * interval, 3),
            "end_seconds": round((start + run) * interval, 3),
            "duration_seconds": round(run * interval, 3),
        }
        for start, run in still_runs
    ]
    longest_still_start_seconds = (
        round(longest_still_start * interval, 3)
        if longest_still_start is not None else None
    )
    longest_still_end_seconds = (
        round((longest_still_start + longest_still_run) * interval, 3)
        if longest_still_start is not None else None
    )
    black_runs = []
    for index in black_indices:
        if not black_runs or index > black_runs[-1][-1] + 1:
            black_runs.append([index])
        else:
            black_runs[-1].append(index)
    longest_black_run = max((len(run) for run in black_runs), default=0)
    black_count = len(black_indices)
    black_ratio = black_count / frame_count if frame_count else 0.0
    persistent_black = longest_black_run >= 2 or black_ratio >= 0.01
    warnings = []
    observations = []
    if black_count and not persistent_black:
        observations.append({
            "code": "isolated_dark_frame",
            "count": black_count,
            "timestamps_seconds": [round(index * interval, 3) for index in black_indices],
            "message": "僅有孤立的近黑抽樣影格，視為轉場觀察項，不單獨阻擋發布",
        })
    if persistent_black:
        warnings.append({
            "code": "dark_frames_detected", "count": black_count,
            "ratio": round(black_ratio, 4),
            "timestamps_seconds": [round(index * interval, 3) for index in black_indices],
            "longest_consecutive_samples": longest_black_run,
            "message": "連續或占比明顯的近乎全黑畫面，需要修正",
        })
    if len(differences) >= 3 and duplicate_ratio >= stall_ratio_threshold:
        # An episode-wide ratio cannot distinguish slow pans/holds from a
        # continuous freeze. Keep it as context; only a sustained consecutive
        # run is promoted to a visual warning by analyze_rendered_video().
        observations.append({
            "code": "high_near_duplicate_ratio",
            "count": duplicate_count,
            "ratio": round(duplicate_ratio, 4),
            "message": "整體相鄰影格相似度偏高；需搭配連續靜止時長判斷，不單獨視為停格缺陷",
        })
    average_luma = round(sum(luma_means) / len(luma_means), 3)
    minimum_luma = round(min(luma_means), 3)
    if average_luma < luma_average_floor:
        warnings.append({
            "code": "low_average_luma",
            "average_luma": average_luma,
            "floor": luma_average_floor,
            "message": "成片平均亮度低於下限，畫面偏暗；請拉高投影片背景與圖表線條亮度後重渲",
        })
    below_minimum = [
        round(index * interval, 3)
        for index, value in enumerate(luma_means) if round(value, 3) < luma_minimum_floor
    ]
    if len(below_minimum) >= 2:
        warnings.append({
            "code": "low_minimum_luma",
            "minimum_luma": minimum_luma,
            "floor": luma_minimum_floor,
            "count": len(below_minimum),
            "timestamps_seconds": below_minimum,
            "message": "成片出現多個過暗抽樣影格；請檢查該段背景與線條對比",
        })
    elif len(below_minimum) == 1:
        observations.append({
            "code": "isolated_low_luma_frame",
            "timestamps_seconds": below_minimum,
            "message": "僅有一個抽樣影格亮度低於下限，視為孤立觀察項，不單獨阻擋發布",
        })

    return {
        "sample_count": frame_count,
        "black_frame_count": black_count,
        "near_duplicate_pair_count": duplicate_count,
        "near_duplicate_ratio": round(duplicate_ratio, 4),
        "longest_still_run_samples": longest_still_run,
        "longest_still_run_start_seconds": longest_still_start_seconds,
        "longest_still_run_end_seconds": longest_still_end_seconds,
        "still_runs": still_run_list,
        "dark_frame_timestamps_seconds": [round(index * interval, 3) for index in black_indices],
        "observations": observations,
        "average_luma": average_luma,
        "minimum_luma": minimum_luma,
        "average_frame_difference": round(
            sum(differences) / len(differences), 3
        ) if differences else None,
        "warning_count": len(warnings),
        "warnings": warnings,
        "status": "warning" if warnings else "ok",
    }


def profile_for_output(pipeline, label):
    """Return per-format sampling cadence and configurable main-video stop-frame threshold."""
    key = "short" if "short" in str(pipeline).lower() or "short" in str(label).lower() else "main"
    profile = dict(VISUAL_QA_PROFILES[key])
    if key == "main":
        from scripts.production_rules import visual_qa_rules
        profile["still_run_warning_seconds"] = visual_qa_rules()["main_still_run_warning_seconds"]
    return profile


_STILL_BREAK_KINDS = ("chart_closeup", "broll", "number_animation")


def plan_still_breaks(slide_starts, slide_durations, *, max_still_seconds=15.0):
    """Plan visual cuts for slides that would otherwise stay static too long.

    A slide longer than ``max_still_seconds`` gets a cut at every multiple of
    that limit, alternating chart close-up, B-roll and number animation so the
    same device is never used twice in a row on one slide. The plan is a
    pre-render advisory: the renderer records it in the B-roll manifest and
    the QA report so a human can verify the cuts landed.
    """
    limit = max(1.0, float(max_still_seconds or 15.0))
    plan = []
    for index, (start, duration) in enumerate(zip(slide_starts, slide_durations)):
        start = float(start or 0.0)
        duration = float(duration or 0.0)
        if duration <= limit:
            continue
        cut_number = 0
        cut_at = limit
        while cut_at < duration:
            plan.append({
                "slide_index": index,
                "start_seconds": round(start, 3),
                "cut_seconds": round(start + cut_at, 3),
                "cut_offset_seconds": round(cut_at, 3),
                "slide_duration_seconds": round(duration, 3),
                "kind": _STILL_BREAK_KINDS[cut_number % len(_STILL_BREAK_KINDS)],
            })
            cut_number += 1
            cut_at += limit
    return plan


def _still_run_warning_threshold(profile, effective_interval):
    """Do not claim to detect short stalls when sparse sampling cannot resolve them."""
    configured = max(0.0, float(profile.get("still_run_warning_seconds") or 0.0))
    sampling_resolution = max(0.0, float(effective_interval)) * 3.0
    return round(max(configured, sampling_resolution), 3)


def analyze_rendered_video(path, duration_seconds, *, pipeline="unknown", label="main",
                           sample_interval_seconds=None, max_samples=None):
    """Extract small RGB samples with FFmpeg and return diagnostics, never failing a render."""
    profile = profile_for_output(pipeline, label)
    interval = float(sample_interval_seconds or profile["sample_interval_seconds"])
    limit = max(4, int(max_samples or profile["max_samples"]))
    duration = max(0.0, float(duration_seconds or 0.0))
    if not os.path.isfile(path) or duration <= 0:
        return {
            "status": "skipped", "reason": "missing_file_or_duration",
            "sample_count": 0, "warning_count": 0, "warnings": [],
            "profile": profile,
        }
    effective_interval = max(interval, duration / limit)
    try:
        result = subprocess.run(
            [
                "ffmpeg", "-v", "error", "-i", path,
                "-vf", f"fps={1.0 / effective_interval:.6f},scale={FRAME_WIDTH}:{FRAME_HEIGHT}:flags=area",
                "-frames:v", str(limit), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
            ],
            check=True, capture_output=True, timeout=90,
        )
        metrics = analyze_frame_samples(result.stdout, sample_interval_seconds=effective_interval)
        still_run_seconds = round(
            metrics.get("longest_still_run_samples", 0) * effective_interval, 3
        )
        metrics["longest_still_run_seconds"] = still_run_seconds
        still_limit = _still_run_warning_threshold(profile, effective_interval)
        sampling_limited = effective_interval > interval + 0.001
        if sampling_limited:
            metrics.setdefault("observations", []).append({
                "code": "sampling_resolution_limited",
                "requested_interval_seconds": round(interval, 3),
                "actual_interval_seconds": round(effective_interval, 3),
                "message": "影片長度超出抽樣上限可維持的解析度；這代表檢查能力受限，不代表畫面本身有缺陷",
            })
        if still_run_seconds >= still_limit:
            metrics["warnings"].append({
                "code": "long_still_run_suspected",
                "duration_seconds": still_run_seconds,
                "start_seconds": metrics.get("longest_still_run_start_seconds"),
                "end_seconds": metrics.get("longest_still_run_end_seconds"),
                "threshold_seconds": still_limit,
                "message": "連續抽樣畫面長時間幾乎沒有變化，請檢查該段是否過度靜止",
            })
            metrics["warning_count"] = len(metrics["warnings"])
            metrics["status"] = "warning"
        metrics.update({
            "profile": profile,
            "requested_sample_interval_seconds": round(interval, 3),
            "sample_interval_seconds": round(effective_interval, 3),
            "still_run_detection_limit_seconds": still_limit,
            "sampling_resolution_limited": sampling_limited,
            "analysis_method": "FFmpeg sampled RGB24 frames; luminance, adjacent-frame difference and format-specific still-run threshold",
        })
        metrics["warning_count"] = len(metrics["warnings"])
        if metrics["warnings"]:
            metrics["status"] = "warning"
        elif metrics.get("sample_count", 0) == 0:
            metrics["status"] = "unverified"
        else:
            metrics["status"] = "ok"
        return metrics
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        return {
            "status": "skipped", "reason": f"frame_analysis_unavailable:{type(error).__name__}",
            "sample_count": 0, "warning_count": 0, "warnings": [],
            "profile": profile,
        }



def _rendered_scene_sample_times(start, end):
    """Sample three points within the actual B-roll interval, not one fragile midpoint."""
    duration = max(0.0, float(end) - float(start))
    if duration <= 0:
        return []
    if duration < 1.5:
        return [round((float(start) + float(end)) / 2.0, 3)]
    return [
        round(float(start) + duration * fraction, 3)
        for fraction in (0.20, 0.50, 0.80)
    ]


def _rendered_scene_crop_filter(composition):
    """Inspect the actual photo/video panel for split layouts instead of cropping the text column."""
    if str(composition or "").lower() in {"side_panel", "split_panel"}:
        # Mini Story places its visual panel in the rightmost ~34% of the frame.
        return (
            "crop=iw*0.38:ih*0.78:iw*0.60:ih*0.01,"
            "scale=336:336:force_original_aspect_ratio=decrease,"
            "pad=336:336:(ow-iw)/2:(oh-ih)/2"
        )
    return "scale=384:384:force_original_aspect_ratio=increase,crop=336:336"


def audit_rendered_scene_relevance(video_path, visual_timeline, *, max_scenes=12):
    """CLIP-check three representative frames from the actual rendered B-roll region.

    Side-panel layouts are cropped to the visual panel, not the central text column.
    A scene uses the same two-of-three frame floor as B-roll selection. This avoids
    blocking a valid clip because one midpoint frame or the wrong half of a split
    slide happened to be sampled; the CLIP threshold itself is not lowered.
    """
    candidates = []
    for item in visual_timeline or []:
        # F3：橫式備援來源 pixabay_horizontal_crop 同樣是 Pixabay 素材，
        # 必須納入成片相關性抽查；只有 native_fallback 才跳過。
        if not str(item.get("source") or "").lower().startswith("pixabay"):
            continue
        # J-R6：每素材自己的 search_query（I1 欄位）優先於整幕複合 query；
        # 沒有 search_query 時才退回整幕 query。
        query = str(item.get("search_query") or item.get("query") or "").strip()
        if not query:
            continue
        try:
            start = float(item.get("start_seconds") or item.get("start") or 0.0)
            end = float(item.get("end_seconds") or 0.0)
        except (TypeError, ValueError):
            continue
        if end <= start:
            continue
        try:
            broll_seconds = float(item.get(
                "pixabay_seconds", item.get("playback_seconds", end - start)
            ) or 0.0)
        except (TypeError, ValueError):
            broll_seconds = 0.0
        broll_end = min(end, start + max(0.0, broll_seconds))
        sample_times = _rendered_scene_sample_times(start, broll_end)
        if not sample_times:
            continue
        candidates.append({
            "segment": item.get("segment", item.get("slide")),
            "query": query,
            "timestamp_seconds": sample_times[1] if len(sample_times) == 3 else sample_times[0],
            "sample_timestamps_seconds": sample_times,
            "broll_start_seconds": round(start, 3),
            "broll_end_seconds": round(broll_end, 3),
            "source": item.get("source"),
            "composition": item.get("composition") or "",
        })

    if len(candidates) > max_scenes:
        indexes = [
            round(index * (len(candidates) - 1) / max(1, max_scenes - 1))
            for index in range(max_scenes)
        ]
        candidates = [candidates[index] for index in sorted(set(indexes))]

    if not candidates:
        return {
            "status": "not_applicable", "attempted": 0,
            "accepted": 0, "rejected": 0, "unavailable": 0, "scenes": [],
        }

    from media.broll_visual_relevance import (
        score_image_relevance, MIN_MEAN_SIMILARITY, MIN_FRAME_SIMILARITY,
        _query_phrases,
    )

    results = []
    for candidate in candidates:
        result = dict(candidate)
        try:
            frame_scores = []
            frame_details = []
            with tempfile.TemporaryDirectory(prefix="rendered_scene_qa_") as directory:
                for sample_index, timestamp in enumerate(candidate["sample_timestamps_seconds"], 1):
                    frame_path = os.path.join(directory, f"scene-{sample_index}.jpg")
                    subprocess.run(
                        [
                            "ffmpeg", "-v", "error", "-ss", f"{timestamp:.3f}",
                            "-i", video_path, "-frames:v", "1", "-vf",
                            _rendered_scene_crop_filter(candidate.get("composition")),
                            "-q:v", "3", frame_path,
                        ],
                        check=True, capture_output=True, timeout=35,
                    )
                    # J-R6：每幀對短 query（每條 ≤2 詞）評分、取最高分，
                    # 不再拿整句複合 query 去評（CLIP 對整句只打 0.116–0.148，
                    # 好素材也被否）。短 query 由 _query_phrases 展開。
                    short_queries = _query_phrases(candidate["query"])
                    scored = score_image_relevance(
                        frame_path, short_queries or candidate["query"]
                    )
                    if scored.get("available"):
                        try:
                            frame_scores.append(float(scored.get("score") or 0.0))
                        except (TypeError, ValueError):
                            pass
                        frame_details.append(scored)
            if len(frame_scores) < 2:
                result["status"] = "unavailable"
                result["reason"] = "insufficient_rendered_frame_samples"
                result["relevance"] = {
                    "available": False,
                    "accepted": False,
                    "score": round(sum(frame_scores) / len(frame_scores), 4) if frame_scores else 0.0,
                    "frame_scores": [round(value, 4) for value in frame_scores],
                    "sampled_frames": len(frame_scores),
                    "reason": "insufficient_rendered_frame_samples",
                }
            else:
                mean_score = sum(frame_scores) / len(frame_scores)
                matching_frames = sum(
                    value >= MIN_FRAME_SIMILARITY for value in frame_scores
                )
                accepted_scene = (
                    mean_score >= MIN_MEAN_SIMILARITY
                    and matching_frames >= 2
                )
                result["relevance"] = {
                    "available": True,
                    "accepted": accepted_scene,
                    "score": round(mean_score, 4),
                    "frame_scores": [round(value, 4) for value in frame_scores],
                    "matching_frames": matching_frames,
                    "sampled_frames": len(frame_scores),
                    "threshold": MIN_MEAN_SIMILARITY,
                    "frame_threshold": MIN_FRAME_SIMILARITY,
                    "query_phrases": list(dict.fromkeys(
                        phrase
                        for detail in frame_details
                        for phrase in (detail.get("query_phrases") or [])
                    )),
                    "reason": "visual_match" if accepted_scene else "visual_similarity_below_threshold",
                    "model": "open_clip:ViT-B-32:laion2b_s34b_b79k",
                }
                result["status"] = "accepted" if accepted_scene else "rejected"
        except Exception as error:
            # QA/model failures are diagnostics, not render failures. The caller keeps
            # the scene and records this as unavailable unless technical media QA fails.
            result["status"] = "unavailable"
            result["reason"] = f"scene_relevance_unavailable:{type(error).__name__}"
            result["error"] = str(error)[:500]
        results.append(result)

    accepted = sum(item["status"] == "accepted" for item in results)
    rejected = sum(item["status"] == "rejected" for item in results)
    unavailable = sum(item["status"] == "unavailable" for item in results)
    status = "warning" if rejected else "unavailable" if unavailable and not accepted else "ok"
    return {
        "status": status,
        "attempted": len(results),
        "accepted": accepted,
        "rejected": rejected,
        "unavailable": unavailable,
        "model": "OpenCLIP ViT-B-32 laion2b_s34b_b79k",
        "threshold": MIN_MEAN_SIMILARITY,
        "frame_threshold": MIN_FRAME_SIMILARITY,
        "sampling": "three frames at 20/50/80% of each actual B-roll interval; side-panel layouts crop the visual panel",
        "scenes": results,
    }
