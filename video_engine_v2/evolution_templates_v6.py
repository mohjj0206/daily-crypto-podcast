#!/usr/bin/env python3
"""Cycle 6 (2026-12-21 evening) self-learning visual templates — engine v2.6 opt-in library.

Self-contained and additive: no production module imports this file, and no
existing function signature or production builder is changed.

Exports (formalized from /workspace/daily_evolution/20261221_20/):
  - v2_hidden_mechanism : Surface narrative (left) -> animated X-ray scanner bridge ->
                          3x 30fps eased proportion bars (right) + verified takeaway strip.
                          REPLACES the sparse v2_dual_contradiction split-screen.
                          (HTML scene in scenes_evolution_v6.html)
  - v2_timeline_domino  : horizontal 4-node historical cycle domino timeline with a 30fps
                          sweeping glow bar, node-by-node card pop-in and gold pulsing
                          "2026 NOW" ring. (HTML scene in scenes_evolution_v6.html)
  - v2_psychology_gauge : sentiment needle vs smart-money bars (carried from Cycle 5)
  - v2_evidence_board   : investigative board with spotlight photo + stamp (carried from Cycle 5)
  - render_laomo_desk_v2: physical-bezel Laomo desk — TV graphic flush inside the measured
                          physical bezel corners, recessed inner-edge shadow, glass sheen,
                          warm-room colour match, and a foreground hand/arm mask so Laomo's
                          pointing hand stays cleanly IN FRONT of the glass.

HTML scenes are rendered by render_evolution_v6.mjs (loads scenes_evolution_v6.html).
Status: Cycle 6 Pass 2 videoReview 7.0/10 (met the >= 7.0 merge bar). Archived as an
opt-in library; production builders are not rewired.

CLI smoke render:
  python3 -m video_engine_v2.evolution_templates_v6 --out-dir /tmp/evo_v6_smoke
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
SCENES_HTML = HERE / "scenes_evolution_v6.html"
RENDERER = HERE / "render_evolution_v6.mjs"
DEFAULT_LAOMO_CLIP = REPO / "assets/laomo_v2/clips/point-screen-grey.mp4"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

HTML_TEMPLATES = (
    "v2_hidden_mechanism",
    "v2_timeline_domino",
    "v2_psychology_gauge",
    "v2_evidence_board",
)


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
    headline: str = "流動性暗門 × 交易所外流追蹤",
    tv_kpi_val: float = 3800.0,
    tv_kpi_prefix: str = "+$",
    tv_kpi_unit: str = "億",
    tv_caption: str = "銀行體系準備金與短期流動性回補",
    tv_bullet1: str = "現貨 ETF 與巨鯨同步把籌碼提進冷錢包",
    tv_bullet2: str = "交易所可售比特幣餘額再創六年新低",
    tv_header: str = "LIQUIDITY DESK // 美元流動性與鏈上籌碼",
    tv_live_tag: str = "ON-CHAIN LIVE",
) -> Path:
    """Cycle 5/6 Millimeter-calibrated perspective-warped TV desk over native 30fps
    point-screen-grey.mp4. Pass 2: measured inner-bezel corners, recessed edge shadow, glass sheen, zero spill."""
    W, H, FPS_OUT = 1920, 1080, 30
    total = max(1, int(round(dur * FPS_OUT)))
    F = lambda s: ImageFont.truetype(FONT_BOLD, s)

    # Pass 2: exact inner corners of the physical dark wall-TV bezel, measured on the
    # 1920x1080 plate of point-screen-grey.mp4 (scale=-1:1080, crop=1920:1080:30:0).
    # TL, TR, BR, BL — flush inside the bezel, matching its vanishing-point angle.
    quad = [(1068, 176), (1902, 40), (1890, 827), (1072, 748)]
    SW, SH = 1000, 680
    coeffs = _perspective_coeffs(quad, (0, 0, SW, SH))

    mask_poly = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask_poly).polygon(quad, fill=255)
    # 1.5px soft anti-aliased edge so the insert blends into the physical frame
    mask_poly = mask_poly.filter(ImageFilter.GaussianBlur(1.5))
    mask_np = np.asarray(mask_poly).astype(np.float32) / 255.0

    # Recessed inner-bezel shadow: 7px gradient inset on all four edges (screen space).
    yy, xx = np.mgrid[0:SH, 0:SW]
    dist = np.minimum(np.minimum(xx, SW - 1 - xx), np.minimum(yy, SH - 1 - yy)).astype(np.float32)
    shadow_w = 7.0
    shad = np.clip(1.0 - dist / shadow_w, 0.0, 1.0) ** 1.55
    inner_shadow = np.zeros((SH, SW, 4), dtype=np.uint8)
    inner_shadow[..., 3] = (shad * 145.0).astype(np.uint8)

    # Very subtle diagonal studio-light glass reflection (~4% peak opacity).
    diag = (xx / float(SW)) * 0.62 + (1.0 - yy / float(SH)) * 0.38
    band = np.exp(-((diag - 0.40) ** 2) / (2.0 * 0.055 ** 2))
    band2 = np.exp(-((diag - 0.58) ** 2) / (2.0 * 0.016 ** 2))
    sheen_a = np.clip(band * 0.038 + band2 * 0.018, 0.0, 0.048)
    sheen = np.zeros((SH, SW, 4), dtype=np.uint8)
    sheen[..., 0] = 228
    sheen[..., 1] = 234
    sheen[..., 2] = 242
    sheen[..., 3] = (sheen_a * 255.0).astype(np.uint8)
    inner_shadow_img = Image.fromarray(inner_shadow, "RGBA")
    sheen_img = Image.fromarray(sheen, "RGBA")

    scan = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scan)
    for y in range(0, SH, 4):
        sd.line([(0, y), (SW, y)], fill=(0, 0, 0, 26))

    hud = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hud)
    hd.rounded_rectangle([36, 34, 386, 102], radius=10, fill=(7, 11, 24, 222))
    hd.rounded_rectangle([36, 34, 45, 102], radius=4, fill=(250, 204, 21, 250))
    hd.text((58, 43), kicker, font=F(18), fill=(250, 204, 21, 255))
    hd.text((58, 68), headline, font=F(22), fill=(248, 250, 252, 255))
    for y in range(915, H):
        a = int(140 * ((y - 915) / (H - 915)))
        hd.line([(0, y), (W, y)], fill=(0, 0, 0, a))

    def screen_frame(t: float) -> Image.Image:
        img = Image.new("RGBA", (SW, SH), (5, 13, 32, 244))
        glow = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([SW * 0.12, SH * 0.06, SW * 0.88, SH * 0.94], fill=(14, 65, 120, 75))
        glow = glow.filter(ImageFilter.GaussianBlur(55))
        img.alpha_composite(glow)
        d = ImageDraw.Draw(img)

        breath = 0.5 + 0.5 * np.sin(t * 3.5)
        d.rectangle([10, 10, SW - 11, SH - 11], outline=(56, 189, 248, int(130 + 70 * breath)), width=4)

        s1 = _ease_out_cubic((t - 0.04) / 0.35)
        roll = _ease_out_quart((t - 0.10) / max(0.8, dur * 0.62))
        s3 = _ease_out_cubic((t - dur * 0.28) / 0.35)
        s4 = _ease_out_cubic((t - dur * 0.42) / 0.35)
        s5 = _ease_out_cubic((t - dur * 0.54) / 0.35)

        if s1 > 0.01:
            d.rectangle([54, 52, 54 + int(892 * s1), 58], fill=(56, 189, 248, int(240 * s1)))
            d.text((54, 74), tv_header, font=F(28), fill=(56, 189, 248, int(255 * s1)))
            d.rounded_rectangle([720, 68, 946, 114], radius=8, fill=(6, 78, 59, int(235 * s1)))
            d.ellipse([736, 83, 752, 99], fill=(52, 211, 153, int(255 * s1)))
            d.text((762, 76), tv_live_tag, font=F(24), fill=(236, 253, 245, int(255 * s1)))

        if roll > 0.005:
            val = int(round(tv_kpi_val * roll))
            kpi_txt = f"{tv_kpi_prefix}{val:,}{tv_kpi_unit}"
            d.text((52, 146), kpi_txt, font=F(146), fill=(52, 211, 153, 255))
            mw = 660
            d.rounded_rectangle([58, 344, 58 + mw, 368], radius=12, fill=(148, 163, 184, 65))
            fw = max(12, int(mw * roll))
            d.rounded_rectangle([58, 344, 58 + fw, 368], radius=12, fill=(52, 211, 153, 245))
            d.ellipse([58 + fw - 14, 342, 58 + fw + 14, 370], fill=(236, 253, 245, 255))

        if s3 > 0.01:
            d.text((58, 398), tv_caption, font=F(36), fill=(248, 250, 252, int(255 * s3)))
        if s4 > 0.01:
            d.rounded_rectangle([58, 466, 942, 534], radius=12, fill=(15, 23, 42, int(210 * s4)), outline=(56, 189, 248, int(150 * s4)), width=2)
            d.ellipse([80, 492, 96, 508], fill=(250, 204, 21, int(255 * s4)))
            d.text((112, 480), tv_bullet1, font=F(30), fill=(226, 232, 240, int(255 * s4)))
        if s5 > 0.01:
            d.rounded_rectangle([58, 554, 942, 622], radius=12, fill=(15, 23, 42, int(210 * s5)), outline=(52, 211, 153, int(160 * s5)), width=2)
            d.ellipse([80, 580, 96, 596], fill=(52, 211, 153, int(255 * s5)))
            d.text((112, 568), tv_bullet2, font=F(30), fill=(226, 232, 240, int(255 * s5)))

        img.alpha_composite(scan)
        img.alpha_composite(inner_shadow_img)
        img.alpha_composite(sheen_img)
        # Slight contrast / gamma match to the warm room lighting.
        arr = np.asarray(img).astype(np.float32)
        rgb = arr[..., :3] / 255.0
        rgb = np.clip((rgb - 0.5) * 0.93 + 0.5, 0.0, 1.0)
        rgb = np.power(rgb, 1.035)
        rgb[..., 0] = np.clip(rgb[..., 0] * 1.018, 0.0, 1.0)
        rgb[..., 2] = np.clip(rgb[..., 2] * 0.982, 0.0, 1.0)
        arr[..., :3] = rgb * 255.0
        return Image.fromarray(arr.astype(np.uint8), "RGBA")

    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(src_clip),
        "-vf", "scale=-1:1080,crop=1920:1080:30:0,fps=30",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ])
    n_src = len(raw) // (W * H * 3)
    src_frames = np.frombuffer(raw[: n_src * W * H * 3], dtype=np.uint8).reshape((n_src, H, W, 3))

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS_OUT),
        "-i", "pipe:0",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS_OUT),
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(total):
        t = fi / FPS_OUT
        idx = fi % (2 * n_src - 2) if n_src > 1 else 0
        if idx >= n_src:
            idx = 2 * n_src - 2 - idx
        bg = Image.fromarray(src_frames[idx], mode="RGB").convert("RGBA")
        scr = screen_frame(t)
        warped = scr.transform((W, H), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)
        bg.paste(warped, (0, 0), mask_poly)
        # Keep Laomo's pointing arm/hand in front of the glass (it occludes the screen).
        src_np = src_frames[idx].astype(np.float32)
        rr, bb = src_np[..., 0], src_np[..., 2]
        fg = np.clip((rr - bb - 8.0) / 28.0, 0.0, 1.0) * np.clip((rr - 35.0) / 40.0, 0.0, 1.0)
        fg = fg * mask_np
        if float(fg.max()) > 0.02:
            fg_img = Image.fromarray((np.clip(fg, 0.0, 1.0) * 255.0).astype(np.uint8), "L")
            fg_img = fg_img.filter(ImageFilter.GaussianBlur(0.6))
            bg.paste(Image.fromarray(src_frames[idx], "RGB"), (0, 0), fg_img)
        bg.alpha_composite(hud)
        proc.stdin.write(bg.convert("RGB").tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"Laomo desk v2 encode failed for {out_mp4}")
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
        if (params.get("photo_path") or params.get("photo_abs")) and not params.get("photo_url"):
            pp = Path(params.get("photo_path") or params["photo_abs"])
            pp = pp if pp.is_absolute() else REPO / pp
            params["photo_url"] = "file://" + str(pp.resolve())
        params.setdefault("shot_dur", float(j["dur"]))
        manifest.append({"id": j.get("id", j["scene"]), "scene": j["scene"],
                         "start": float(j.get("start", 0.0)), "dur": float(j["dur"]),
                         "params": params, "out": str(Path(j["out"]).resolve())})
    wd = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="evo_v6_"))
    wd.mkdir(parents=True, exist_ok=True)
    mp = wd / "evolution_v6_manifest.json"
    tp = wd / "evolution_v6_timeline.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tp.write_text(json.dumps({"fps": 30}), encoding="utf-8")
    subprocess.run(["node", str(RENDERER), str(mp), str(tp), str(REPO / "assets/vtuber_v2")], check=True)
    return [Path(m["out"]) for m in manifest]


def _smoke(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    render_html_templates([
        {"id": "gauge", "scene": "v2_psychology_gauge", "dur": 3.0, "out": out_dir / "psychology_gauge.mp4",
         "params": {"fear_val": 16, "smart_num": 42}},
        {"id": "board", "scene": "v2_evidence_board", "dur": 3.0, "out": out_dir / "evidence_board.mp4",
         "params": {"photo_path": "assets/evolution_c6/c6_whale_sonar_vault_3d.jpg"}},
        {"id": "hidden", "scene": "v2_hidden_mechanism", "dur": 3.2, "out": out_dir / "hidden_mechanism.mp4",
         "params": {"left_num": -18.4, "left_decimals": 1, "left_unit": "%"}},
        {"id": "domino", "scene": "v2_timeline_domino", "dur": 3.2, "out": out_dir / "timeline_domino.mp4"},
    ], work_dir=out_dir)
    render_laomo_desk_v2(DEFAULT_LAOMO_CLIP, out_dir / "laomo_desk_v2.mp4", 3.0)
    print("smoke ok ->", out_dir)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=Path, required=True)
    _smoke(ap.parse_args().out_dir)
