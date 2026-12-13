"""Verify burned-subtitle timing/content against the final narration audio.

Runs a local Whisper model (tiny or base) over the final narration file and
compares it with the script's subtitle timeline. This runs in the
verification stage only -- it never blocks or breaks the render: when no
Whisper engine is installed, or the audio is missing, it writes a report
with status "skipped" and exits 0.

Only big problems are flagged:
    * drift: a sentence starts more than --drift-threshold (default 0.5s)
      away from where Whisper heard it;
    * content: a whole sentence differs (similarity below threshold), for
      sentences long enough to judge -- single-word differences are NOT
      flagged, because crypto proper nouns are routinely mis-heard.
    * no_match: Whisper heard nothing overlapping the sentence at all.

Toggle (default ON, one flag turns it off):
    DCP_WHISPER_VERIFY_ENABLED=0 / false / no / off

Usage:
    python scripts/verify_subtitles_whisper.py \
        --audio narration.mp3 --timeline subtitles.json \
        [--model tiny|base] [--output whisper_report.json]

Default model is base: on a 5-second synthetic-speech check, tiny
mis-heard whole sentences (similarity ~0.5) while base matched both
sentences cleanly. Tiny stays available via --model tiny when speed
matters more than accuracy.

Timeline format: JSON list of {"start": seconds, "end": seconds,
"text": "..."} (the repo's subtitle-event shape), or an .srt file.
"""
import argparse
import difflib
import json
import os
import re
import sys

_ENV_FLAG = "DCP_WHISPER_VERIFY_ENABLED"
DEFAULT_DRIFT_S = 0.5
DEFAULT_SIMILARITY = 0.55
MIN_CHARS_FOR_CONTENT = 8


def is_enabled(explicit=None):
    """Return True unless explicitly disabled by parameter or env flag."""
    if explicit is not None:
        return bool(explicit)
    return str(os.environ.get(_ENV_FLAG, "true")).strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }


def _normalize(text):
    """Strip punctuation/space/case so transcription noise does not count.

    ``\\w`` matches CJK characters too, so this keeps letters, digits and
    Chinese characters while dropping all punctuation and whitespace.
    """
    return re.sub(r"[^\w]", "", str(text or "")).lower()


def load_timeline(path):
    """Load a subtitle timeline from JSON or SRT.

    Returns a list of {"start": float, "end": float, "text": str}.
    """
    with open(path, "r", encoding="utf-8") as handle:
        raw = handle.read()
    if path.lower().endswith(".srt"):
        return _parse_srt(raw)
    payload = json.loads(raw)
    entries = []
    for item in payload:
        if isinstance(item, dict):
            start = float(item.get("start", 0.0))
            end = float(item.get("end", 0.0))
            text = str(item.get("text", item.get("spoken", "")))
        else:  # (start, end, text) tuple shape, as in media/story_subtitles.py
            start, end, text = float(item[0]), float(item[1]), str(item[2])
        entries.append({"start": start, "end": end, "text": text})
    return entries


def _parse_srt(raw):
    def _to_seconds(stamp):
        hours, minutes, seconds = stamp.replace(",", ".").split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    entries = []
    blocks = re.split(r"\n\s*\n", raw.strip())
    for block in blocks:
        lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
        if len(lines) < 2:
            continue
        match = re.match(
            r"(\d+:\d+:\d+[,.]\d+)\s*-->\s*(\d+:\d+:\d+[,.]\d+)", lines[1]
        )
        if not match:
            continue
        entries.append({
            "start": _to_seconds(match.group(1)),
            "end": _to_seconds(match.group(2)),
            "text": " ".join(lines[2:]),
        })
    return entries


def transcribe(audio_path, model_name="tiny", engine="auto"):
    """Transcribe with a local Whisper engine.

    Returns (segments, engine_used, error). segments is a list of
    {"start", "end", "text"}. error is None on success. Tries openai-whisper
    first, then faster-whisper (same tiny/base models, lighter runtime).
    """
    tried = []
    if engine in ("auto", "openai"):
        try:
            import whisper

            model = whisper.load_model(model_name)
            result = model.transcribe(
                audio_path, language="zh", fp16=False, word_timestamps=True
            )
            segments = [
                {"start": float(s["start"]), "end": float(s["end"]),
                 "text": str(s["text"]).strip(),
                 "words": [
                     {"start": float(w["start"]), "end": float(w["end"]),
                      "word": str(w["word"]).strip()}
                     for w in s.get("words", [])
                 ]}
                for s in result.get("segments", [])
            ]
            return segments, "openai-whisper", None
        except Exception as exc:  # noqa: BLE001 - try the next engine
            tried.append("openai-whisper: %s" % exc)
    if engine in ("auto", "faster"):
        try:
            from faster_whisper import WhisperModel

            model = WhisperModel(model_name, device="cpu", compute_type="int8")
            # Feed decoded PCM instead of a file path: faster-whisper 1.2.1
            # decodes via av.open(..., metadata_errors="ignore"), which
            # newer PyAV (>= 15) removed, so passing a path breaks with
            # "open() got an unexpected keyword argument 'metadata_errors'".
            # ffmpeg is already a hard pipeline dependency, so decode with
            # it and hand faster-whisper a float32 numpy array (16 kHz mono).
            samples = _decode_audio_pcm(audio_path)
            if samples is None:
                raw_segments, _info = model.transcribe(
                    audio_path, language="zh", word_timestamps=True)
            else:
                raw_segments, _info = model.transcribe(
                    samples, language="zh", word_timestamps=True)
            segments = [
                {"start": float(s.start), "end": float(s.end),
                 "text": str(s.text).strip(),
                 "words": [
                     {"start": float(w.start), "end": float(w.end),
                      "word": str(w.word).strip()}
                     for w in (s.words or [])
                 ]}
                for s in raw_segments
            ]
            return segments, "faster-whisper", None
        except Exception as exc:  # noqa: BLE001 - no engine available
            tried.append("faster-whisper: %s" % exc)
    return [], None, "no whisper engine available (%s)" % "; ".join(tried)


def _decode_audio_pcm(audio_path, sample_rate=16000):
    """Decode any audio file to 16 kHz mono float32 samples via ffmpeg.

    Returns a numpy array, or None when ffmpeg is missing / decode fails.
    """
    import shutil
    import subprocess

    if not shutil.which("ffmpeg"):
        return None
    try:
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", audio_path,
             "-ar", str(sample_rate), "-ac", "1",
             "-f", "f32le", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300,
        )
    except Exception:  # noqa: BLE001 - ffmpeg failure means "no PCM"
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    import numpy as np

    return np.frombuffer(proc.stdout, dtype=np.float32)


def compare_timeline(segments, timeline, drift_threshold=DEFAULT_DRIFT_S,
                     similarity_threshold=DEFAULT_SIMILARITY,
                     min_chars_for_content=MIN_CHARS_FOR_CONTENT):
    """Compare Whisper segments against the subtitle timeline.

    Pure function (no I/O, no model) so it is unit-testable. Returns a list
    of issue dicts; [] means the timeline matches the audio.

    Alignment is word-level when the segments carry word timestamps:
    narration is continuous, so Whisper often merges several sentences into
    one long segment -- comparing a whole merged segment against one
    sentence would false-flag drift and content on every sentence. When no
    word timestamps are available it falls back to segment-level matching.
    """
    issues = []
    for index, entry in enumerate(timeline):
        start, end, text = entry["start"], entry["end"], entry["text"]
        overlapping = [
            s for s in segments
            if s["end"] >= start - 1.0 and s["start"] <= end + 1.0
        ]
        if not overlapping:
            issues.append({
                "type": "no_match", "index": index, "start": start, "end": end,
                "text": text,
                "detail": "whisper heard nothing overlapping this sentence",
            })
            continue
        words = [
            w for s in overlapping for w in s.get("words", [])
        ]
        if words:
            in_window = [
                w for w in words
                if start - 0.25 <= (w["start"] + w["end"]) / 2.0 <= end + 0.25
            ]
            if not in_window:
                issues.append({
                    "type": "no_match", "index": index, "start": start,
                    "end": end, "text": text,
                    "detail": "no whisper words inside this sentence window",
                })
                continue
            heard = "".join(w["word"] for w in in_window)
            drift = abs(in_window[0]["start"] - start)
            if drift > drift_threshold:
                issues.append({
                    "type": "drift", "index": index, "start": start, "end": end,
                    "text": text,
                    "detail": "sentence starts %.2fs from first heard word "
                              "(%.2fs)" % (drift, in_window[0]["start"]),
                })
            _check_content(issues, index, start, end, text, heard,
                           similarity_threshold, min_chars_for_content)
            continue
        best = max(
            overlapping,
            key=lambda s: min(s["end"], end) - max(s["start"], start),
        )
        drift = abs(best["start"] - start)
        if drift > drift_threshold:
            issues.append({
                "type": "drift", "index": index, "start": start, "end": end,
                "text": text,
                "detail": "sentence starts %.2fs from whisper segment "
                          "(%.2fs)" % (drift, best["start"]),
            })
        heard = "".join(s["text"] for s in overlapping)
        _check_content(issues, index, start, end, text, heard,
                       similarity_threshold, min_chars_for_content)
    return issues


def _check_content(issues, index, start, end, text, heard,
                   similarity_threshold, min_chars_for_content):
    """Flag a whole-sentence content mismatch (never single-word diffs)."""
    norm_expected = _normalize(text)
    norm_heard = _normalize(heard)
    if len(norm_expected) >= min_chars_for_content and norm_heard:
        ratio = difflib.SequenceMatcher(None, norm_expected, norm_heard).ratio()
        if ratio < similarity_threshold:
            issues.append({
                "type": "content", "index": index, "start": start,
                "end": end, "text": text,
                "detail": "whole sentence differs (similarity %.2f); "
                          "heard %r" % (ratio, heard.strip()),
            })


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Verify subtitle timeline against narration audio (Whisper)."
    )
    parser.add_argument("--audio", required=True)
    parser.add_argument("--timeline", required=True)
    parser.add_argument("--model", default="base", choices=["tiny", "base"])
    parser.add_argument("--engine", default="auto",
                        choices=["auto", "openai", "faster"])
    parser.add_argument("--output", default=None)
    parser.add_argument("--drift-threshold", type=float, default=DEFAULT_DRIFT_S)
    parser.add_argument("--similarity-threshold", type=float,
                        default=DEFAULT_SIMILARITY)
    parser.add_argument("--enabled", action=argparse.BooleanOptionalAction,
                        default=None)
    args = parser.parse_args(argv)

    report = {
        "status": "skipped",
        "engine": None,
        "model": args.model,
        "audio": args.audio,
        "timeline": args.timeline,
        "checked": 0,
        "issues": [],
        "reason": "",
    }
    if not is_enabled(args.enabled):
        report["reason"] = "disabled"
    elif not os.path.exists(args.audio):
        report["reason"] = "audio not found: %s" % args.audio
    else:
        try:
            timeline = load_timeline(args.timeline)
        except Exception as exc:  # noqa: BLE001 - bad timeline is a skip
            report["reason"] = "cannot load timeline: %s" % exc
            timeline = None
        if timeline is not None:
            segments, engine_used, error = transcribe(
                args.audio, model_name=args.model, engine=args.engine
            )
            if error is not None:
                report["reason"] = error
            else:
                report.update({
                    "status": "completed",
                    "engine": engine_used,
                    "checked": len(timeline),
                    "issues": compare_timeline(
                        segments, timeline,
                        drift_threshold=args.drift_threshold,
                        similarity_threshold=args.similarity_threshold,
                    ),
                    "reason": "ok",
                })
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
    print(
        "[whisper-verify] status=%s engine=%s checked=%d issues=%d %s"
        % (report["status"], report["engine"], report["checked"],
           len(report["issues"]), report["reason"])
    )
    # Never fail the pipeline: verification findings are a report, not a gate.
    return 0


if __name__ == "__main__":
    sys.exit(main())
