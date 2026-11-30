"""Rendered-video frame sampling and non-blocking visual quality diagnostics."""

import math
import os
import subprocess


FRAME_WIDTH = 96
FRAME_HEIGHT = 54
FRAME_BYTES = FRAME_WIDTH * FRAME_HEIGHT * 3

# Each format keeps its own editorial rhythm. These are sampling cadences,
# not hard limits on how long an editorial slide may remain on screen.
VISUAL_QA_PROFILES = {
    "short": {"sample_interval_seconds": 1.5, "max_samples": 48, "still_run_warning_seconds": 4.5},
    "main": {"sample_interval_seconds": 6.0, "max_samples": 48, "still_run_warning_seconds": 24.0},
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
                          black_mean_threshold=7.0, black_std_threshold=5.0,
                          duplicate_difference_threshold=1.0,
                          stall_ratio_threshold=0.85):
    """Analyze concatenated RGB24 frames; pure function for deterministic tests."""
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

    luma_means, black_count, differences = [], 0, []
    previous = None
    for index in range(frame_count):
        start = index * frame_size
        frame = frame_bytes[start:start + frame_size]
        mean, deviation = _frame_luma_metrics(frame)
        luma_means.append(mean)
        if mean < black_mean_threshold and deviation < black_std_threshold:
            black_count += 1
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
    for difference in differences:
        if difference <= duplicate_difference_threshold:
            current_still_run += 1
            longest_still_run = max(longest_still_run, current_still_run)
        else:
            current_still_run = 0
    warnings = []
    if black_count:
        warnings.append({
            "code": "dark_frames_detected", "count": black_count,
            "ratio": round(black_count / frame_count, 4),
            "message": "抽樣影格中出現近乎全黑畫面，需確認是否為預期轉場",
        })
    if len(differences) >= 3 and duplicate_ratio >= stall_ratio_threshold:
        warnings.append({
            "code": "visual_stall_suspected", "count": duplicate_count,
            "ratio": round(duplicate_ratio, 4),
            "message": "多數相鄰抽樣影格幾乎相同，可能存在長時間靜止畫面",
        })

    return {
        "sample_count": frame_count,
        "black_frame_count": black_count,
        "near_duplicate_pair_count": duplicate_count,
        "near_duplicate_ratio": round(duplicate_ratio, 4),
        "longest_still_run_samples": longest_still_run,
        "average_luma": round(sum(luma_means) / len(luma_means), 3),
        "minimum_luma": round(min(luma_means), 3),
        "average_frame_difference": round(
            sum(differences) / len(differences), 3
        ) if differences else None,
        "warning_count": len(warnings),
        "warnings": warnings,
        "status": "warning" if warnings else "ok",
    }


def profile_for_output(pipeline, label):
    """Return per-format sampling cadence without imposing a global dwell limit."""
    key = "short" if "short" in str(pipeline).lower() or "short" in str(label).lower() else "main"
    return dict(VISUAL_QA_PROFILES[key])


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
        metrics = analyze_frame_samples(result.stdout)
        still_run_seconds = round(
            metrics.get("longest_still_run_samples", 0) * effective_interval, 3
        )
        metrics["longest_still_run_seconds"] = still_run_seconds
        still_limit = float(profile["still_run_warning_seconds"])
        if still_run_seconds >= still_limit:
            metrics["warnings"].append({
                "code": "long_still_run_suspected",
                "duration_seconds": still_run_seconds,
                "threshold_seconds": still_limit,
                "message": "連續抽樣畫面長時間幾乎沒有變化，請檢查該段是否過度靜止",
            })
            metrics["warning_count"] = len(metrics["warnings"])
            metrics["status"] = "warning"
        metrics.update({
            "profile": profile,
            "sample_interval_seconds": round(effective_interval, 3),
            "analysis_method": "FFmpeg sampled RGB24 frames; luminance, adjacent-frame difference and format-specific still-run threshold",
        })
        return metrics
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        return {
            "status": "skipped", "reason": f"frame_analysis_unavailable:{type(error).__name__}",
            "sample_count": 0, "warning_count": 0, "warnings": [],
            "profile": profile,
        }
