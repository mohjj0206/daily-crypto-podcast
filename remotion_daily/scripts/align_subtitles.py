#!/usr/bin/env python3
"""Per-character subtitle alignment from scene audio (no TTS, no Azure).

For every timeline item that has an ``audio`` file, run ffmpeg
``silencedetect`` to find the speech segments, then distribute the item's
``text`` characters evenly (character-proportional) over the *speech* time
only -- pauses get no characters, so the highlight does not run ahead
during silence. Writes ``src/alignment.json`` as
``{id: [{"ch", "start", "end"}, ...]}`` (seconds, relative to the scene's
own audio start) and writes the same list back into each aligned item's
``align`` field in the timeline.

Items without ``audio`` (or with empty text / speaker "none") are skipped
and any stale ``align`` field is removed so old timings never survive.
An ``audio`` field pointing at a missing file, or audio with no detectable
speech (e.g. a silent placeholder), is a hard error (exit 1): fabricating
timings for silent audio would be a false claim on screen.
"""
import argparse, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SILENCE_START = re.compile(r"silence_start:\s*([0-9.]+)")
SILENCE_END = re.compile(r"silence_end:\s*([0-9.]+)")


def duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], text=True)
    return float(out.strip())


def speech_segments(path: Path, noise_db: float, min_silence: float):
    """Complement of silencedetect intervals within [0, duration]."""
    total = duration(path)
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
         "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
         "-f", "null", "-"],
        capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg silencedetect failed for {path}: "
                           f"{proc.stderr.strip()[-300:]}")
    silences, open_start = [], None
    for line in proc.stderr.splitlines():
        m = SILENCE_START.search(line)
        if m:
            open_start = float(m.group(1))
            continue
        m = SILENCE_END.search(line)
        if m and open_start is not None:
            silences.append((open_start, float(m.group(1))))
            open_start = None
    if open_start is not None:  # silence runs to EOF, no silence_end emitted
        silences.append((open_start, total))
    segments, cursor = [], 0.0
    for start, end in sorted(silences):
        if start > cursor:
            segments.append((cursor, min(start, total)))
        cursor = max(cursor, end)
    if cursor < total:
        segments.append((cursor, total))
    # Drop sub-50ms slivers (clicks / detector noise), keep real speech.
    return total, [(s, e) for s, e in segments if e - s >= 0.05]


def align_text(text: str, segments) -> list:
    """Equal character share of total speech time, mapped back to wall time."""
    chars = list(text)
    speech_total = sum(e - s for s, e in segments)

    def wall(speech_t: float) -> float:
        acc = 0.0
        for s, e in segments:
            if speech_t <= acc + (e - s):
                return s + (speech_t - acc)
            acc += e - s
        return segments[-1][1]

    out = []
    for i, ch in enumerate(chars):
        start = wall(speech_total * i / len(chars))
        end = wall(speech_total * (i + 1) / len(chars))
        out.append({"ch": ch, "start": round(start, 3), "end": round(end, 3)})
    return out


def resolve_audio(name: str, public_dir: Path) -> Path:
    p = Path(name)
    if p.is_absolute() or p.exists():
        return p
    return public_dir / name


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--timeline", default=str(ROOT / "src" / "timeline.json"))
    ap.add_argument("--public-dir", default=str(ROOT / "public"),
                    help="where bare audio filenames live (default: public/)")
    ap.add_argument("--out", default=str(ROOT / "src" / "alignment.json"))
    ap.add_argument("--noise-db", type=float, default=-35.0,
                    help="silencedetect threshold dB (default -35)")
    ap.add_argument("--min-silence", type=float, default=0.15,
                    help="silencedetect min silence seconds (default 0.15)")
    args = ap.parse_args()

    timeline_path = Path(args.timeline)
    data = json.loads(timeline_path.read_text(encoding="utf-8"))
    items = (data.get("items", []) + data.get("shorts", [])) if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        print("GATE FAIL timeline must be a non-empty list or {meta,items,shorts}", file=sys.stderr)
        return 1

    alignment, errors = {}, []
    for it in items:
        scene_id = it.get("id", "?")
        text = str(it.get("text", ""))
        if not it.get("audio") or not text.strip() or it.get("speaker") == "none":
            it.pop("align", None)
            print(f"SKIP {scene_id}: no audio/text to align")
            continue
        audio_path = resolve_audio(str(it["audio"]), Path(args.public_dir))
        if not audio_path.is_file():
            errors.append(f"{scene_id}: audio file not found: {audio_path}")
            continue
        try:
            total, segments = speech_segments(
                audio_path, args.noise_db, args.min_silence)
        except (RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
            errors.append(f"{scene_id}: {exc}")
            continue
        if not segments:
            errors.append(f"{scene_id}: no speech detected in {audio_path.name} "
                          "(silent placeholder? refusing to fabricate timings)")
            continue
        aligned = align_text(text, segments)
        alignment[scene_id] = aligned
        it["align"] = aligned
        speech = sum(e - s for s, e in segments)
        print(f"OK {scene_id}: {len(aligned)} chars, {len(segments)} speech "
              f"segments, speech {speech:.2f}s / audio {total:.2f}s, "
              f"first {aligned[0]['start']:.3f}s last-end {aligned[-1]['end']:.3f}s")

    if errors:
        for e in errors:
            print(f"GATE FAIL {e}", file=sys.stderr)
        return 1
    Path(args.out).write_text(
        json.dumps(alignment, ensure_ascii=False, indent=1), encoding="utf-8")
    timeline_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"alignment -> {args.out} ({len(alignment)} scenes); "
          f"align fields written back -> {timeline_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
