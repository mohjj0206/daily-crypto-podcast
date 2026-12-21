#!/usr/bin/env python3
"""Static-Anchor VTuber Background Stabilization (Cycle 6 Upgrade, engine v2.6).

Formalized from /workspace/daily_evolution/20261221_20/vtuber_stabilizer.py into
video_engine_v2 as a reusable, opt-in library module. No production builder imports it.
Stabilized speaker-bound clips are archived in
assets/vtuber_speaker_bound_clips/stabilized/*_stab.mp4.

Fixes Cycle 5's #1 defect: subtle AI deformation/shimmer of static studio background,
microphone, and desk props while VTuber characters speak and gesture.

Algorithm:
  1. Decode 30fps VTuber clip via FFmpeg scaled cleanly to 1920x1080 RGB24.
  2. Compute temporal median frame M across the clip (represents the locked static studio).
  3. For each frame F_t:
       D_t = GaussianBlur(mean(|F_t - M|, axis=2), sigma=10)
       alpha_bg = clip((10.0 - D_t) / 6.0, 0.0, 0.88)
       F_out = alpha_bg * M + (1 - alpha_bg) * F_t
     - Where D_t >= 10 (moving head/face/mouth/ears/hands): alpha_bg == 0 -> 100% original crisp pixels, ZERO ghosting.
     - Where D_t <= 4 (static studio/desk/mic): alpha_bg == 0.88 -> locked smoothly to temporal median M.
  4. Measure before/after static-region temporal jitter (std dev of pixel diff in low-motion mask)
     and log the improvement percentage.
  5. Encode as high-quality 1920x1080 @ 30fps H.264 (yuv420p, crf 16).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

REPO = Path(__file__).resolve().parent.parent
SRC_DIR = REPO / "assets/vtuber_speaker_bound_clips"

W, H = 1920, 1080
BLUR_FILTER = ImageFilter.GaussianBlur(radius=10.0)


def _gaussian_blur_f32(arr: np.ndarray) -> np.ndarray:
    """Fast C-level GaussianBlur (sigma=10) via Pillow with 0.25-level sub-integer precision in [0..63.75]."""
    scaled = np.clip(arr * 4.0, 0.0, 255.0).astype(np.uint8)
    blurred = Image.fromarray(scaled, mode="L").filter(BLUR_FILTER)
    return np.asarray(blurred, dtype=np.float32) * 0.25


def _probe_video(src_path: Path) -> tuple[int, int, float]:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate",
        "-of", "json", str(src_path),
    ]).decode()
    st = json.loads(out)["streams"][0]
    num, den = st["r_frame_rate"].split("/")
    fps = float(num) / float(den)
    return int(st["width"]), int(st["height"]), fps


def stabilize_clip(src_path: Path, dst_path: Path) -> dict:
    t0 = time.time()
    w_in, h_in, fps_in = _probe_video(src_path)

    # Decode to 1920x1080 @ 30fps rgb24
    dec_cmd = [
        "ffmpeg", "-v", "error", "-i", str(src_path),
        "-vf", f"scale={W}:{H}:flags=lanczos,fps=30",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ]
    raw = subprocess.check_output(dec_cmd)
    frame_bytes = W * H * 3
    n_frames = len(raw) // frame_bytes
    if n_frames == 0:
        raise RuntimeError(f"No frames decoded from {src_path}")

    frames = np.frombuffer(raw[: n_frames * frame_bytes], dtype=np.uint8).reshape((n_frames, H, W, 3))

    # Sample up to 60 evenly spaced frames for fast, accurate temporal median
    if n_frames > 60:
        idx = np.linspace(0, n_frames - 1, 60, dtype=int)
        median_frame = np.median(frames[idx], axis=0).astype(np.float32)
    else:
        median_frame = np.median(frames, axis=0).astype(np.float32)

    # Pass 1: compute smooth motion maps D_t and static mask
    motion_acc = np.zeros((H, W), dtype=np.float32)
    d_maps: list[np.ndarray] = []
    for i in range(n_frames):
        diff = np.mean(np.abs(frames[i].astype(np.float32) - median_frame), axis=2)
        d_t = _gaussian_blur_f32(diff)
        d_maps.append(d_t)
        motion_acc += d_t
    mean_motion = motion_acc / n_frames
    static_mask = mean_motion < 6.0
    static_pct = float(np.mean(static_mask) * 100.0)

    # Pass 2: blend with conservative soft background-anchor weight & encode H.264 crf 16
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    enc_cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", "30",
        "-i", "pipe:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "16",
        "-pix_fmt", "yuv420p", "-r", "30",
        "-movflags", "+faststart",
        str(dst_path),
    ]
    proc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)

    before_diffs = []
    after_diffs = []
    prev_orig = None
    prev_stab = None

    for i in range(n_frames):
        f_fl = frames[i].astype(np.float32)
        d_t = d_maps[i]
        alpha_bg = np.clip((10.0 - d_t) / 6.0, 0.0, 0.88)
        a3 = alpha_bg[:, :, None]
        out_fl = a3 * median_frame + (1.0 - a3) * f_fl
        out_u8 = np.clip(np.rint(out_fl), 0, 255).astype(np.uint8)
        proc.stdin.write(out_u8.tobytes())

        if prev_orig is not None:
            diff_b = np.mean(f_fl - prev_orig, axis=2)[static_mask]
            diff_a = np.mean(out_fl - prev_stab, axis=2)[static_mask]
            before_diffs.append(float(np.std(diff_b)))
            after_diffs.append(float(np.std(diff_a)))
        prev_orig = f_fl
        prev_stab = out_fl

    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg encode failed (rc={ret}) for {dst_path}")

    jitter_before = float(np.mean(before_diffs)) if before_diffs else 0.0
    jitter_after = float(np.mean(after_diffs)) if after_diffs else 0.0
    reduction_pct = ((jitter_before - jitter_after) / jitter_before * 100.0) if jitter_before > 1e-6 else 0.0

    info = {
        "src": str(src_path),
        "dst": str(dst_path),
        "input_res": f"{w_in}x{h_in}",
        "input_fps": round(fps_in, 2),
        "frames": n_frames,
        "static_region_pct": round(static_pct, 1),
        "jitter_before_std": round(jitter_before, 4),
        "jitter_after_std": round(jitter_after, 4),
        "jitter_reduction_pct": round(reduction_pct, 2),
        "elapsed_s": round(time.time() - t0, 2),
    }
    print(
        f"[STAB] {src_path.name} -> {dst_path.name} | {n_frames}f ({w_in}x{h_in}->{W}x{H}) | "
        f"static={static_pct:.1f}% | jitter std: {jitter_before:.3f} -> {jitter_after:.3f} "
        f"(-{reduction_pct:.1f}%) | {info['elapsed_s']}s"
    )
    return info


def stabilized_name(src: Path) -> Path:
    """Return the conventional output name: <stem>_stab.mp4."""
    return src.with_name(f"{src.stem}_stab.mp4")


def stabilize_many(pairs: list[tuple[Path, Path]], report_path: Path | None = None) -> dict:
    """Stabilize several clips and optionally write a JSON report."""
    results = [stabilize_clip(Path(a), Path(b)) for a, b in pairs]
    avg_red = float(np.mean([r["jitter_reduction_pct"] for r in results])) if results else 0.0
    summary = {"clips": results, "avg_jitter_reduction_pct": round(avg_red, 2)}
    if report_path is not None:
        Path(report_path).parent.mkdir(parents=True, exist_ok=True)
        Path(report_path).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] Stabilized {len(results)} clips. Average jitter reduction: -{avg_red:.2f}%.")
    return summary


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(
        description="Static-anchor stabilization of 30fps VTuber clips (locks static studio/mic/desk props "
                    "to the temporal median while keeping moving faces/hands crisp).",
        epilog="Examples:\n"
               "  python3 -m video_engine_v2.vtuber_stabilizer in.mp4 out_stab.mp4\n"
               "  python3 -m video_engine_v2.vtuber_stabilizer --out-dir assets/vtuber_speaker_bound_clips/stabilized "
               "--clips dual_cat_talks_explain.mp4 dog_solo_analyze.mp4",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("src", nargs="?", type=Path, help="input clip (single-clip mode)")
    ap.add_argument("dst", nargs="?", type=Path, help="output clip (single-clip mode)")
    ap.add_argument("--clips", nargs="+", help="batch mode: clip file names inside --src-dir")
    ap.add_argument("--src-dir", type=Path, default=SRC_DIR, help=f"batch input dir (default: {SRC_DIR})")
    ap.add_argument("--out-dir", type=Path, help="batch output dir (default: <src-dir>/stabilized)")
    ap.add_argument("--report", type=Path, help="write JSON metrics report here")
    a = ap.parse_args(argv)

    if a.clips:
        out_dir = a.out_dir or (a.src_dir / "stabilized")
        pairs = [(a.src_dir / c, out_dir / stabilized_name(Path(c)).name) for c in a.clips]
        stabilize_many(pairs, a.report or (out_dir / "stabilization_report.json"))
    elif a.src and a.dst:
        info = stabilize_clip(a.src, a.dst)
        if a.report:
            a.report.parent.mkdir(parents=True, exist_ok=True)
            a.report.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        ap.error("provide SRC DST, or --clips NAME [NAME ...] with --out-dir")


if __name__ == "__main__":
    main()
