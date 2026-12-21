#!/usr/bin/env python3
"""Cycle 5 (2026-12-21 noon) self-learning visual templates — opt-in library.

Self-contained and additive: no production module imports this file, and no
existing function signature or production builder is changed.

Templates archived from /workspace/daily_evolution/20261221_13/:
  - v2_psychology_gauge : 30fps sentiment needle (Fear & Greed) vs smart-money accumulation bars
                          (HTML scene in scenes_evolution_v5.html)
  - v2_evidence_board   : dark investigative board — spotlight Ken Burns photo, glowing pin,
                          animated dashed bezier wire, dossier card + WordBoundary-synced stamp
                          (HTML scene in scenes_evolution_v5.html)
  - render_laomo_desk_v2: Laomo broadcast desk with TV-perspective card inset ~4% inside the
                          bezel on all 4 sides, LIVE tag embedded inside the TV header,
                          native 30fps point-screen-grey.mp4 source

Deliberately NOT included: the Cycle 5 v2_dual_contradiction split-screen variant, which
spot checks found nearly empty (sparse content / tiny corner text).

Status: Cycle 5 scored 4.5/10 (< 7.0 baseline), so these are archived for reuse and review,
not wired into the daily pipeline.

CLI smoke render:
  python3 -m video_engine_v2.evolution_templates_v5 --out-dir /tmp/evo_v5_smoke
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SCENES_HTML = HERE / "scenes_evolution_v5.html"
RENDERER = HERE / "render_evolution_v5.mjs"
DEFAULT_LAOMO_CLIP = REPO / "assets/laomo_v2/clips/point-screen-grey.mp4"

HTML_TEMPLATES = ("v2_psychology_gauge", "v2_evidence_board")


def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _ease_out_quart(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 4


def _perspective_coeffs(dst_quad, src_rect):
    """Return PIL PERSPECTIVE coeffs mapping output dst_quad -> input src_rect corners."""
    (x0, y0, x1, y1) = src_rect
    src = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    A, B = [], []
    for (X, Y), (x, y) in zip(dst_quad, src):
        A.append([X, Y, 1, 0, 0, 0, -x * X, -x * Y]); B.append(x)
        A.append([0, 0, 0, X, Y, 1, -y * X, -y * Y]); B.append(y)
    res = np.linalg.solve(np.asarray(A, dtype=float), np.asarray(B, dtype=float))
    return tuple(res.tolist())


def render_laomo_desk_v2(
    src_clip: Path,
    out_mp4: Path,
    dur: float,
    kicker: str = "老莫分析 // ON-CHAIN DESK",
    headline: str = "交易所籌碼淨外流追蹤",
    tv_kpi_val: float = 38.0,
    tv_kpi_prefix: str = "-$",
    tv_kpi_unit: str = "億",
    tv_caption: str = "7 日交易所比特幣淨外流規模",
    tv_bullet1: str = "主力持續把現貨提進冷錢包鎖倉",
    tv_bullet2: str = "交易所可售餘額創 6 年新低",
) -> Path:
    """Cycle 5 Upgrade: Millimeter-calibrated perspective-warped TV desk over native 30fps
    point-screen-grey.mp4. ZERO top-right pill overlap (status tag lives inside TV header),
    clean top-left nameplate clear of Laomo's ear, 30fps eased rolling KPI & stepped reveal."""
    W, H, FPS_OUT = 1920, 1080, 30
    total = max(1, int(round(dur * FPS_OUT)))
    font_path = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
    F = lambda s: ImageFont.truetype(font_path, s)

    # Exact inner corners of the dark-blue TV panel in point-screen-grey.mp4
    # after scale=-1:1080,crop=1920:1080:30:0
    # Pass 2: inset ~4% inside the measured inner screen boundary so the card
    # and its cyan frame keep a comfortable dark margin from the physical bezel
    # on all 4 sides (right edge especially). TV is static across the clip.
    # Full inner-screen quad was [(1070, 180), (1896, 38), (1894, 832), (1072, 756)].
    quad = [(1103, 201), (1859, 80), (1857, 793), (1105, 733)]
    SW, SH = 1000, 680
    coeffs = _perspective_coeffs(quad, (0, 0, SW, SH))

    # Build antialiased polygon mask slightly inset (2px) so dark TV bezel stays 100% crisp
    mask_poly = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask_poly).polygon(quad, fill=255)
    mask_poly = mask_poly.filter(ImageFilter.GaussianBlur(0.8))

    # Pre-build scanline overlay
    scan = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scan)
    for y in range(0, SH, 4):
        sd.line([(0, y), (SW, y)], fill=(0, 0, 0, 26))

    # Pre-build clean top-left nameplate (x=48..366, y=34..102 — pure wall, 100% clear of ear!)
    # Plus subtle bottom scrim for subtitle readability. NO top-right pill!
    hud = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hud)
    hd.rounded_rectangle([36, 34, 336, 102], radius=10, fill=(7, 11, 24, 222))
    hd.rounded_rectangle([36, 34, 45, 102], radius=4, fill=(250, 204, 21, 250))
    hd.text((58, 43), kicker, font=F(18), fill=(250, 204, 21, 255))
    hd.text((58, 68), headline, font=F(22), fill=(248, 250, 252, 255))
    for y in range(915, H):
        a = int(135 * ((y - 915) / (H - 915)))
        hd.line([(0, y), (W, y)], fill=(0, 0, 0, a))

    def screen_frame(t: float) -> Image.Image:
        img = Image.new("RGBA", (SW, SH), (5, 13, 32, 242))
        d = ImageDraw.Draw(img)

        # Subtle radial glow
        glow = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([SW * 0.12, SH * 0.06, SW * 0.88, SH * 0.94], fill=(14, 65, 120, 75))
        glow = glow.filter(ImageFilter.GaussianBlur(55))
        img.alpha_composite(glow)
        d = ImageDraw.Draw(img)

        # Subtle inner screen frame
        breath = 0.5 + 0.5 * np.sin(t * 3.5)
        d.rectangle([10, 10, SW - 11, SH - 11], outline=(56, 189, 248, int(130 + 70 * breath)), width=4)

        # Top header INSIDE TV screen (includes LIVE ON-CHAIN tag cleanly inside bezel!)
        s1 = _ease_out_cubic((t - 0.04) / 0.35)
        roll = _ease_out_quart((t - 0.10) / max(0.8, dur * 0.65))
        s3 = _ease_out_cubic((t - dur * 0.30) / 0.35)
        s4 = _ease_out_cubic((t - dur * 0.44) / 0.35)
        s5 = _ease_out_cubic((t - dur * 0.56) / 0.35)

        if s1 > 0.01:
            d.rectangle([54, 52, 54 + int(892 * s1), 58], fill=(56, 189, 248, int(240 * s1)))
            d.text((54, 74), "ON-CHAIN SETTLEMENT // 交易所籌碼流向", font=F(30), fill=(56, 189, 248, int(255 * s1)))
            # Embedded LIVE badge inside TV top-right (zero overlap with bezel!)
            d.rounded_rectangle([720, 68, 946, 114], radius=8, fill=(6, 78, 59, int(235 * s1)))
            d.ellipse([736, 83, 752, 99], fill=(52, 211, 153, int(255 * s1)))
            d.text((762, 76), "ON-CHAIN LIVE", font=F(24), fill=(236, 253, 245, int(255 * s1)))

        # Big 30fps eased rolling KPI
        if roll > 0.005:
            val = int(round(tv_kpi_val * roll))
            kpi_txt = f"{tv_kpi_prefix}{val}{tv_kpi_unit}"
            d.text((52, 138), kpi_txt, font=F(176), fill=(52, 211, 153, 255))
            # Glowing progress meter
            mw = 640
            d.rounded_rectangle([58, 354, 58 + mw, 378], radius=12, fill=(148, 163, 184, 65))
            fw = max(12, int(mw * roll))
            d.rounded_rectangle([58, 354, 58 + fw, 378], radius=12, fill=(52, 211, 153, 245))
            d.ellipse([58 + fw - 14, 352, 58 + fw + 14, 380], fill=(236, 253, 245, 255))

        if s3 > 0.01:
            d.text((58 + int((1 - s3) * 24), 406), tv_caption, font=F(42), fill=(248, 250, 252, int(255 * s3)))
        if s4 > 0.01:
            y = 486
            d.ellipse([60, y + 10, 82, y + 32], fill=(250, 204, 21, int(255 * s4)))
            d.text((100 + int((1 - s4) * 24), y), tv_bullet1, font=F(36), fill=(250, 204, 21, int(255 * s4)))
        if s5 > 0.01:
            y = 548
            d.ellipse([60, y + 10, 82, y + 32], fill=(203, 213, 225, int(255 * s5)))
            d.text((100 + int((1 - s5) * 24), y), tv_bullet2, font=F(36), fill=(203, 213, 225, int(255 * s5)))

        # Subtle diagonal glass reflection sweep
        sweep_x = int(-260 + (t / max(0.5, dur)) * (SW + 520))
        refl = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
        ImageDraw.Draw(refl).polygon(
            [(sweep_x, 0), (sweep_x + 120, 0), (sweep_x - 80, SH), (sweep_x - 200, SH)],
            fill=(255, 255, 255, 16),
        )
        img.alpha_composite(refl)
        img.alpha_composite(scan)
        return img

    # Decode native 30fps frames from point-screen-grey.mp4 scaled to 1920x1080 (crop x=30)
    dec_cmd = [
        "ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(src_clip),
        "-vf", "scale=-1:1080,crop=1920:1080:30:0,fps=30",
        "-frames:v", str(total), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ]
    dec = subprocess.Popen(dec_cmd, stdout=subprocess.PIPE)

    enc_cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS_OUT), "-i", "pipe:0",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", str(out_mp4),
    ]
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)

    frame_bytes = W * H * 3
    for i in range(total):
        raw = dec.stdout.read(frame_bytes)
        if len(raw) < frame_bytes:
            break
        base = Image.frombytes("RGB", (W, H), raw).convert("RGBA")
        scr = screen_frame(i / FPS_OUT)
        warped = scr.transform((W, H), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)
        # Apply crisp inner-bezel polygon mask
        r, g, b, a = warped.split()
        a_np = (np.array(a, dtype=np.uint16) * np.array(mask_poly, dtype=np.uint16) // 255).astype(np.uint8)
        warped.putalpha(Image.fromarray(a_np, mode="L"))
        base.alpha_composite(warped)
        base.alpha_composite(hud)
        enc.stdin.write(base.convert("RGB").tobytes())

    dec.stdout.close()
    dec.wait()
    enc.stdin.close()
    enc.wait()
    if enc.returncode != 0:
        raise RuntimeError(f"Laomo v2 encode failed: {enc.returncode}")
    return out_mp4




def render_html_templates(jobs: list[dict[str, Any]], work_dir: Path | None = None) -> list[Path]:
    """Render opt-in HTML template jobs at 30fps.

    Each job: {"scene": "v2_psychology_gauge"|"v2_evidence_board", "dur": float,
               "out": path, "start": float?, "params": dict?}.
    If params has "photo_path" (repo-relative or absolute) it is converted to "photo_url".
    """
    manifest = []
    for j in jobs:
        if j["scene"] not in HTML_TEMPLATES:
            raise ValueError(f"Unknown evolution template scene: {j['scene']} (allowed: {HTML_TEMPLATES})")
        params = dict(j.get("params") or {})
        if params.get("photo_path") and not params.get("photo_url"):
            pp = Path(params["photo_path"])
            pp = pp if pp.is_absolute() else REPO / pp
            params["photo_url"] = "file://" + str(pp.resolve())
        params.setdefault("shot_dur", float(j["dur"]))
        manifest.append({"id": j.get("id", j["scene"]), "scene": j["scene"],
                         "start": float(j.get("start", 0.0)), "dur": float(j["dur"]),
                         "params": params, "out": str(Path(j["out"]).resolve())})
    wd = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="evo_v5_"))
    wd.mkdir(parents=True, exist_ok=True)
    mp = wd / "evolution_v5_manifest.json"
    tp = wd / "evolution_v5_timeline.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tp.write_text(json.dumps({"fps": 30}), encoding="utf-8")
    subprocess.run(["node", str(RENDERER), str(mp), str(tp), str(REPO / "assets/vtuber_v2")], check=True)
    return [Path(m["out"]) for m in manifest]


def _smoke(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    render_html_templates([
        {"id": "gauge", "scene": "v2_psychology_gauge", "dur": 3.0, "out": out_dir / "psychology_gauge.mp4",
         "params": {"fear_val": 18, "smart_num": 42}},
        {"id": "board", "scene": "v2_evidence_board", "dur": 3.0, "out": out_dir / "evidence_board.mp4",
         "params": {"photo_path": "assets/eth_ep01_long/federal_reserve_eccles_building.jpg"}},
    ], work_dir=out_dir)
    render_laomo_desk_v2(DEFAULT_LAOMO_CLIP, out_dir / "laomo_desk_v2.mp4", 3.0)
    print("smoke ok ->", out_dir)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=Path, required=True)
    _smoke(ap.parse_args().out_dir)
