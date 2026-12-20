"""Strictly speaker-bound 30fps VTuber clip registry & visual focus compositing.

Formalized in daily-crypto-podcast-grokbot/video_engine_v2 for GitHub Actions & local builds.
Eliminates blind clip looping by validating (speaker, framing, emotion) at build time
and applying smooth non-waveform visual speaker focus on dual-host shots.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image, ImageDraw, ImageFont

Speaker = Literal["cat", "dog"]
Framing = Literal["solo", "dual"]

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CLIP_DIR = REPO_ROOT / "assets" / "vtuber_speaker_bound_clips"

CLIP_REGISTRY: dict[tuple[Speaker, Framing, str], str] = {
    ("cat", "solo", "explain"): "cat_solo_explain.mp4",
    ("cat", "solo", "curious"): "cat_solo_curious.mp4",
    ("cat", "solo", "shocked"): "cat_solo_shocked.mp4",
    ("cat", "solo", "roast"): "cat_solo_roast.mp4",
    ("cat", "solo", "emphasize"): "cat_solo_emphasize.mp4",
    ("dog", "solo", "analyze"): "dog_solo_analyze.mp4",
    ("dog", "solo", "warn"): "dog_solo_warn.mp4",
    ("dog", "solo", "excited"): "dog_solo_excited.mp4",
    ("dog", "solo", "deadpan"): "dog_solo_deadpan.mp4",
    ("dog", "solo", "summarize"): "dog_solo_summarize.mp4",
    ("cat", "dual", "explain"): "dual_cat_talks_explain.mp4",
    ("cat", "dual", "roast"): "dual_cat_talks_roast.mp4",
    ("cat", "dual", "serious"): "dual_cat_talks_serious.mp4",
    ("dog", "dual", "explain"): "dual_dog_talks_explain.mp4",
    ("dog", "dual", "excited"): "dual_dog_talks_excited.mp4",
    ("dog", "dual", "warn"): "dual_dog_talks_warn.mp4",
}

_FOCUS_MASKS: dict[tuple[int, int, Speaker], np.ndarray] = {}


def resolve_vtuber_clip(
    speaker: Speaker,
    framing: Framing,
    emotion: str,
    clip_dir: Path = DEFAULT_CLIP_DIR,
) -> Path:
    """Strictly resolve a speaker-bound 30fps VTuber clip. Never falls back across speakers."""
    key = (speaker, framing, emotion)
    if key not in CLIP_REGISTRY:
        valid = [k[2] for k in CLIP_REGISTRY if k[0] == speaker and k[1] == framing]
        raise ValueError(
            f"Invalid VTuber clip key {key}. Valid emotions for ({speaker}, {framing}): {valid}"
        )
    path = clip_dir / CLIP_REGISTRY[key]
    if not path.exists():
        raise FileNotFoundError(f"Speaker-bound VTuber clip missing: {path}")
    return path


def get_dual_focus_mask(w: int, h: int, speaker: Speaker) -> np.ndarray:
    """Smooth horizontal luminance multiplier: +6% on speaking half, -24% on listening half."""
    key = (w, h, speaker)
    if key in _FOCUS_MASKS:
        return _FOCUS_MASKS[key]
    xs = np.linspace(0.0, 1.0, w, dtype=np.float32)
    t = np.clip((xs - 0.43) / 0.14, 0.0, 1.0)
    smooth = t * t * (3.0 - 2.0 * t)
    gain = (1.06 * (1.0 - smooth) + 0.76 * smooth) if speaker == "cat" else (0.76 * (1.0 - smooth) + 1.06 * smooth)
    mask = np.broadcast_to(gain[None, :, None], (h, w, 1)).copy()
    _FOCUS_MASKS[key] = mask
    return mask


def apply_focus_np(frame_rgb: np.ndarray, speaker: Speaker, framing: Framing) -> np.ndarray:
    """Fast vectorized speaker focus on a 1920x1080 uint8 RGB array."""
    if framing != "dual":
        return frame_rgb
    h, w, _ = frame_rgb.shape
    mask = get_dual_focus_mask(w, h, speaker)
    return np.clip(frame_rgb.astype(np.float32) * mask, 0, 255).astype(np.uint8)


def build_header_overlay(
    w: int,
    h: int,
    kicker: str,
    headline: str,
    font_bold_path: str,
    speaker: Speaker,
    framing: Framing | None = None,
    right_badge: str | None = None,
) -> Image.Image:
    """Pre-render static top header + speaker accent bar as an RGBA overlay."""
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    accent_rgb = (135, 128, 255) if speaker == "cat" else (255, 195, 75)

    for y in range(126):
        alpha = int(195 * (1.0 - y / 126.0) ** 1.35)
        d.line([(0, y), (w, y)], fill=(8, 12, 24, alpha))

    if framing == "dual":
        if speaker == "cat":
            d.rectangle([0, 0, w // 2 - 12, 6], fill=(116, 108, 255, 225))
        else:
            d.rectangle([w // 2 + 12, 0, w, 6], fill=(245, 166, 35, 225))
    elif framing == "solo":
        d.rectangle([0, 0, w, 6], fill=(*accent_rgb, 215))

    f_k = ImageFont.truetype(font_bold_path, 22)
    f_h = ImageFont.truetype(font_bold_path, 34)
    d.rounded_rectangle([42, 22, 50, 100], radius=4, fill=(*accent_rgb, 255))
    d.text((66, 20), kicker, font=f_k, fill=(*accent_rgb, 255))
    d.text((68, 54), headline, font=f_h, fill=(0, 0, 0, 160))
    d.text((66, 52), headline, font=f_h, fill=(255, 255, 255, 255))

    if right_badge:
        f_b = ImageFont.truetype(font_bold_path, 22)
        bb = d.textbbox((0, 0), right_badge, font=f_b)
        bw = bb[2] - bb[0] + 36
        bh = 44
        bx2 = w - 42
        bx1 = bx2 - bw
        by1 = 26
        is_2026 = "2026" in right_badge
        bg_col = (217, 70, 50, 240) if is_2026 else (22, 30, 52, 225)
        border_col = (255, 209, 102, 255) if is_2026 else (120, 150, 210, 200)
        d.rounded_rectangle([bx1, by1, bx2, by1 + bh], radius=10, fill=bg_col, outline=border_col, width=2)
        d.text((bx1 + 18, by1 + 8), right_badge, font=f_b, fill=(255, 255, 255, 255))

    return overlay


def render_speaker_vtuber_shot(
    speaker: Speaker,
    framing: Framing,
    emotion: str,
    out_mp4: str | Path,
    dur: float,
    clip_dir: Path = DEFAULT_CLIP_DIR,
    kicker: str | None = None,
    headline: str | None = None,
    right_badge: str | None = None,
    push_in: float = 0.035,
    font_bold_path: str = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
) -> Path:
    """Render a strictly speaker-bound 30fps VTuber shot with dual-host focus & subtle push-in.

    - Resolves native 1920x1080 @ 30fps AI clip from assets/vtuber_speaker_bound_clips/
    - Applies smooth luminance focus (+6% speaking half, -24% listening half) on dual shots
    - Applies subtle 30fps eased camera push-in (1.00 -> 1.00 + push_in)
    - Adds bottom subtitle readability scrim (y=910..1080) and optional editorial header overlay
    - Zero waveforms, zero 2D mouth patches, zero cardboard bobbing
    """
    import subprocess

    src = resolve_vtuber_clip(speaker, framing, emotion, clip_dir=clip_dir)
    out_path = Path(out_mp4)
    w, h, fps = 1920, 1080, 30
    total_frames = max(1, int(round(dur * fps)))

    scrim = np.ones((h, w, 1), dtype=np.float32)
    for y in range(910, h):
        frac = (y - 910) / float(h - 910)
        scrim[y, :, 0] = 1.0 - 0.52 * (frac ** 1.15)

    header_rgb = None
    header_alpha = None
    if kicker or headline or right_badge:
        ov = build_header_overlay(
            w, h,
            kicker=kicker or ("以太喵" if speaker == "cat" else "比特汪"),
            headline=headline or "",
            font_bold_path=font_bold_path,
            speaker=speaker,
            framing=framing,
            right_badge=right_badge,
        )
        ov_arr = np.asarray(ov, dtype=np.float32)
        header_rgb = ov_arr[:, :, :3]
        header_alpha = (ov_arr[:, :, 3:4] / 255.0)

    dec_cmd = [
        "ffmpeg", "-v", "error",
        "-stream_loop", "-1",
        "-i", str(src),
        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},setsar=1",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-frames:v", str(total_frames),
        "-",
    ]
    enc_cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
        "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        str(out_path),
    ]

    dec = subprocess.Popen(dec_cmd, stdout=subprocess.PIPE)
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)
    frame_bytes = w * h * 3

    try:
        for i in range(total_frames):
            raw = dec.stdout.read(frame_bytes)
            if len(raw) < frame_bytes:
                break
            arr = np.frombuffer(raw, dtype=np.uint8).reshape((h, w, 3))

            if push_in > 0.001:
                p = i / max(1.0, float(total_frames - 1))
                ease = 1.0 - (1.0 - p) ** 3
                zoom = 1.0 + push_in * ease
                if zoom > 1.0005:
                    cw = int(round(w / zoom))
                    ch = int(round(h / zoom))
                    if framing == "dual":
                        cx = int(w * (0.46 if speaker == "cat" else 0.54))
                    else:
                        cx = w // 2
                    x0 = max(0, min(w - cw, cx - cw // 2))
                    y0 = max(0, min(h - ch, (h - ch) // 2))
                    cropped = Image.fromarray(arr[y0:y0 + ch, x0:x0 + cw]).resize((w, h), Image.Resampling.BILINEAR)
                    arr = np.asarray(cropped, dtype=np.uint8)

            arr = apply_focus_np(arr, speaker, framing)
            f_arr = arr.astype(np.float32) * scrim

            if header_rgb is not None and header_alpha is not None:
                f_arr = f_arr * (1.0 - header_alpha) + header_rgb * header_alpha

            out_u8 = np.clip(f_arr, 0, 255).astype(np.uint8)
            enc.stdin.write(out_u8.tobytes())
    finally:
        if dec.stdout:
            dec.stdout.close()
        if enc.stdin:
            enc.stdin.close()
        dec.wait()
        ret = enc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg encode failed for speaker_vtuber shot {out_path} (exit {ret})")

    return out_path
