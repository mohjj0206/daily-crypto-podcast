"""Local, sampled ASR checks against the final rendered audio track."""
from __future__ import annotations
import difflib, os, re, shutil, subprocess, tempfile


def _plain_text(value):
    text = re.sub(r"\s+", "", str(value or "")).lower()
    return re.sub(r"[^0-9a-z\u3400-\u9fff]", "", text)


def _sample_windows(start_seconds, end_seconds, *, count=3, window_seconds=18.0):
    try:
        start, end = max(0.0, float(start_seconds)), max(0.0, float(end_seconds))
        count, window = max(1, min(8, int(count))), max(4.0, min(30.0, float(window_seconds)))
    except (TypeError, ValueError):
        return []
    span = end - start
    if span <= 0:
        return []
    if span <= window:
        return [(round(start, 3), round(span, 3))]
    actual_window, windows = min(window, span / count), []
    for index in range(count):
        center = start + span * ((index + 0.5) / count)
        left = max(start, min(end - actual_window, center - actual_window / 2))
        candidate = (round(left, 3), round(actual_window, 3))
        if not windows or candidate[0] >= windows[-1][0] + windows[-1][1] - 0.05:
            windows.append(candidate)
    return windows



def _merge_intervals(intervals):
    """Return the union of valid [start, end] intervals."""
    rows = []
    for left, right in intervals or []:
        try:
            left, right = float(left), float(right)
        except (TypeError, ValueError):
            continue
        if right > left:
            rows.append((left, right))
    merged = []
    for left, right in sorted(rows):
        if not merged or left > merged[-1][1]:
            merged.append([left, right])
        else:
            merged[-1][1] = max(merged[-1][1], right)
    return [(left, right) for left, right in merged]


def _interval_union_seconds(intervals):
    return sum(right - left for left, right in _merge_intervals(intervals))


def _narration_sample_windows(narration_segments, *, count=3, max_segment_seconds=30.0):
    """Choose whole, short narration chunks so the ASR comparison is not clipped."""
    rows = []
    for item in narration_segments or []:
        if not isinstance(item, dict) or not str(item.get("text") or "").strip():
            continue
        try:
            left = max(0.0, float(item.get("start_seconds", item.get("start"))))
            right = float(item.get("end_seconds", item.get("end")))
        except (TypeError, ValueError):
            continue
        if 3.0 <= right - left <= max_segment_seconds:
            rows.append((left, right))
    if not rows:
        return []
    count = max(1, min(8, int(count)))
    try:
        max_segment_seconds = max(4.0, min(30.0, float(max_segment_seconds)))
    except (TypeError, ValueError):
        max_segment_seconds = 30.0
    selected = []
    if len(rows) <= count:
        selected = rows
    else:
        for index in range(count):
            position = round(index * (len(rows) - 1) / max(1, count - 1))
            if rows[position] not in selected:
                selected.append(rows[position])
    return [(round(left, 3), round(right - left, 3)) for left, right in selected]


def _expected_text_for_window(narration_segments, start, end):
    pieces = []
    for item in narration_segments or []:
        if not isinstance(item, dict):
            continue
        try:
            left = float(item.get("start_seconds", item.get("start")))
            right = float(item.get("end_seconds", item.get("end")))
        except (TypeError, ValueError):
            continue
        overlap = max(0.0, min(end, right) - max(start, left))
        segment_duration = max(0.0, right - left)
        if segment_duration and overlap / segment_duration >= 0.65 and str(item.get("text") or "").strip():
            pieces.append(str(item["text"]).strip())
    return " ".join(pieces)


def audit_final_audio(media_path, narration_segments, *, duration_seconds=None,
                      sample_count=None, window_seconds=None, threshold=None):
    """Transcribe selected windows from the final MP4 using local faster-whisper."""
    if str(os.environ.get("ASR_AUDIT_ENABLED", "true")).lower() in {"0", "false", "no", "off"}:
        return {"status": "not_checked", "reason": "disabled_by_configuration", "samples": []}
    if not media_path or not os.path.isfile(media_path):
        return {"status": "not_checked", "reason": "final_media_file_missing", "samples": []}
    if not shutil.which("ffmpeg"):
        return {"status": "not_checked", "reason": "ffmpeg_unavailable", "samples": []}
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return {"status": "not_checked", "reason": "faster_whisper_not_installed", "samples": []}
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError):
        duration = 0.0
    spoken = []
    for item in narration_segments or []:
        if not isinstance(item, dict) or not str(item.get("text") or "").strip():
            continue
        try:
            left = max(0.0, float(item.get("start_seconds", item.get("start"))))
            right = float(item.get("end_seconds", item.get("end")))
        except (TypeError, ValueError):
            continue
        if right > left:
            spoken.append((left, right))
    if not spoken:
        return {"status": "not_checked", "reason": "narration_timeline_missing", "samples": []}
    speech_intervals = _merge_intervals(spoken)
    speech_start = min(row[0] for row in speech_intervals)
    speech_end = max(row[1] for row in speech_intervals)
    narration_duration = _interval_union_seconds(speech_intervals)
    if duration > 0:
        speech_end = min(speech_end, duration)
    try:
        count = max(1, min(8, int(
            sample_count if sample_count is not None else os.environ.get("ASR_SAMPLE_COUNT", "3")
        )))
    except (TypeError, ValueError):
        count = 3
    try:
        window = max(4.0, min(30.0, float(
            window_seconds if window_seconds is not None else os.environ.get("ASR_WINDOW_SECONDS", "18")
        )))
    except (TypeError, ValueError):
        window = 18.0
    try:
        minimum = max(0.0, min(1.0, float(
            threshold if threshold is not None else os.environ.get("ASR_SIMILARITY_THRESHOLD", "0.36")
        )))
    except (TypeError, ValueError):
        minimum = 0.36
    # Honour ASR_WINDOW_SECONDS: only compare complete TTS chunks that fit the
    # requested window, avoiding silent configuration drift.
    windows = _narration_sample_windows(
        narration_segments, count=count, max_segment_seconds=window
    )
    if not windows:
        return {
            "status": "not_checked", "reason": "no_comparable_narration_chunks",
            "samples": [], "requested_sample_count": count,
            "requested_sample_window_seconds": round(window, 3),
            "narration_span_seconds": round(max(0.0, speech_end - speech_start), 3),
            "narration_duration_seconds": round(narration_duration, 3),
            "sampled_narration_seconds": 0.0,
            "sampled_narration_coverage_ratio": 0.0,
        }
    sampled_intervals = _merge_intervals(
        (max(speech_left, start), min(speech_right, start + length))
        for start, length in windows
        for speech_left, speech_right in speech_intervals
    )
    sampled_seconds = sum(right - left for left, right in sampled_intervals)
    narration_span = max(0.0, speech_end - speech_start)
    sampled_coverage = min(1.0, sampled_seconds / narration_duration) if narration_duration else 0.0
    model_name = os.environ.get("ASR_MODEL", "base").strip() or "base"
    language = os.environ.get("ASR_LANGUAGE", "zh").strip() or "zh"
    cache_dir = os.environ.get("HF_HOME") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface")
    samples, findings = [], []
    try:
        model = WhisperModel(model_name, device="cpu", compute_type="int8", download_root=cache_dir)
        with tempfile.TemporaryDirectory(prefix="podcast-asr-") as temp_dir:
            for index, (start, length) in enumerate(windows, 1):
                wav_path = os.path.join(temp_dir, "sample-" + str(index) + ".wav")
                subprocess.run([
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(start),
                    "-i", media_path, "-t", str(length), "-vn", "-ac", "1", "-ar", "16000",
                    "-c:a", "pcm_s16le", "-y", wav_path,
                ], check=True, capture_output=True, timeout=120)
                segments, info = model.transcribe(
                    wav_path, language=language, beam_size=1, vad_filter=True,
                    condition_on_previous_text=False,
                )
                recognized = list(segments)
                actual = " ".join(str(row.text or "").strip() for row in recognized).strip()
                expected = _expected_text_for_window(narration_segments, start, start + length)
                left, right = _plain_text(expected), _plain_text(actual)
                similarity = difflib.SequenceMatcher(None, left, right, autojunk=False).ratio() if left and right else 0.0
                logprobs = [float(row.avg_logprob) for row in recognized if getattr(row, "avg_logprob", None) is not None]
                samples.append({
                    "sample": index, "start_seconds": start, "duration_seconds": length,
                    "expected_chars": len(left), "recognized_chars": len(right),
                    "similarity": round(similarity, 4), "threshold": round(minimum, 4),
                    "language": getattr(info, "language", language),
                    "avg_logprob": round(sum(logprobs) / len(logprobs), 4) if logprobs else None,
                    "recognized_text": actual[:1200],
                })
                if not right or similarity < minimum:
                    findings.append({
                        "code": "final_audio_asr_mismatch",
                        "message": "最終 MP4 音軌抽樣辨識結果與該時間段旁白稿差異偏大，請核對實際播報、剪接及音軌。",
                        "details": {"sample": index, "start_seconds": start,
                                    "similarity": round(similarity, 4), "threshold": round(minimum, 4)},
                    })
    except Exception as error:
        return {"status": "not_checked", "reason": "asr_runtime_unavailable:" + type(error).__name__,
                "model": model_name, "samples": samples, "findings": []}
    return {
        "status": "warning" if findings else "passed", "model": "faster-whisper/" + model_name,
        "device": "cpu", "compute_type": "int8", "language": language,
        "sample_count": len(samples), "requested_sample_count": count,
        "requested_sample_window_seconds": round(window, 3),
        "sample_window_seconds": round(sum(row[1] for row in windows), 3),
        "sampled_narration_seconds": round(sampled_seconds, 3),
        "narration_span_seconds": round(narration_span, 3),
        "narration_duration_seconds": round(narration_duration, 3),
        "sampled_narration_coverage_ratio": round(sampled_coverage, 4),
        "similarity_threshold": round(minimum, 4), "samples": samples, "findings": findings,
        "policy": "抽查最終 MP4 音軌；ASR 是診斷工具，不取代人工聽審，也不因辨識不確定而阻斷有效成片。",
    }
