#!/usr/bin/env python3
"""Assemble 正片 → 老莫分析 v2 → 固定片尾.

The main daily report already ends with the fixed channel outro. This helper
splits that outro off the tail (default last 10 seconds), inserts the Laomo
segment immediately before it with a 0.6s crossfade on both joins, normalizes
to 1920x1080 @ 30fps, masters audio to -14 LUFS, and writes a QA report.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def audit(path: Path) -> dict[str, Any]:
    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
            text=True,
        )
    )
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a = next((s for s in probe["streams"] if s["codec_type"] == "audio"), {})
    blk = subprocess.run(
        ["ffmpeg", "-i", str(path), "-vf", "blackdetect=d=0.25:pix_th=0.05", "-an", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    black = re.findall(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)", blk)
    loud = subprocess.run(
        ["ffmpeg", "-i", str(path), "-af", "loudnorm=I=-14:TP=-1.5:LRA=8:print_format=json", "-vn", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    m = re.search(r'"input_i"\s*:\s*"(-?[0-9.]+)"', loud)
    return {
        "path": str(path),
        "duration_s": round(float(probe["format"]["duration"]), 3),
        "width": int(v["width"]),
        "height": int(v["height"]),
        "fps": v.get("r_frame_rate"),
        "audio_sr": int(a["sample_rate"]) if a.get("sample_rate") else None,
        "audio_channels": a.get("channels"),
        "lufs": float(m.group(1)) if m else None,
        "black_frame_events": len(black),
        "size_mb": round(path.stat().st_size / (1024 * 1024), 2),
    }


def assemble_full(
    main_mp4: Path,
    laomo_mp4: Path,
    out_mp4: Path,
    outro_seconds: float = 10.0,
    crossfade: float = 0.6,
    report_path: Path | None = None,
) -> dict[str, Any]:
    main_dur = probe_duration(main_mp4)
    laomo_dur = probe_duration(laomo_mp4)
    if outro_seconds <= crossfade + 0.2:
        raise ValueError("outro_seconds must be longer than the crossfade")
    if main_dur <= outro_seconds + 1.0:
        raise ValueError(f"main video ({main_dur:.2f}s) is too short to split a {outro_seconds:.2f}s outro")

    body_end = main_dur - outro_seconds
    xf = crossfade
    off1 = body_end - xf
    off2 = (body_end + laomo_dur - xf) - xf

    vf = (
        f"[0:v]trim=start=0:end={body_end:.3f},setpts=PTS-STARTPTS,fps=30,"
        f"scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1,format=yuv420p[vb];"
        f"[1:v]setpts=PTS-STARTPTS,fps=30,"
        f"scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1,format=yuv420p[vl];"
        f"[0:v]trim=start={body_end:.3f},setpts=PTS-STARTPTS,fps=30,"
        f"scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1,format=yuv420p[vo];"
        f"[0:a]atrim=start=0:end={body_end:.3f},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[ab];"
        f"[1:a]asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[al];"
        f"[0:a]atrim=start={body_end:.3f},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[ao];"
        f"[vb][vl]xfade=transition=fade:duration={xf:.3f}:offset={off1:.3f}[v1];"
        f"[v1][vo]xfade=transition=fade:duration={xf:.3f}:offset={off2:.3f}[vout];"
        f"[ab][al]acrossfade=d={xf:.3f}:c1=tri:c2=tri[a1];"
        f"[a1][ao]acrossfade=d={xf:.3f}:c1=tri:c2=tri[amix];"
        f"[amix]loudnorm=I=-14:TP=-1.5:LRA=8[aout]"
    )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(main_mp4),
            "-i", str(laomo_mp4),
            "-filter_complex", vf,
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )

    qa = audit(out_mp4)
    qa["assembly"] = {
        "main_duration_s": round(main_dur, 3),
        "laomo_duration_s": round(laomo_dur, 3),
        "outro_seconds": outro_seconds,
        "crossfade_s": xf,
        "body_end_s": round(body_end, 3),
        "expected_duration_s": round(main_dur + laomo_dur - 2 * xf, 3),
        "order": ["main_body", "laomo_v2", "fixed_outro"],
    }
    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
    return qa


def main() -> None:
    ap = argparse.ArgumentParser(description="Assemble main daily report + 老莫分析 v2 + fixed outro")
    ap.add_argument("--main-mp4", required=True)
    ap.add_argument("--laomo-mp4", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--outro-seconds", type=float, default=10.0)
    ap.add_argument("--crossfade", type=float, default=0.6)
    ap.add_argument("--report", default=None)
    args = ap.parse_args()
    qa = assemble_full(
        Path(args.main_mp4),
        Path(args.laomo_mp4),
        Path(args.out),
        outro_seconds=args.outro_seconds,
        crossfade=args.crossfade,
        report_path=Path(args.report) if args.report else None,
    )
    print(json.dumps(qa, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
