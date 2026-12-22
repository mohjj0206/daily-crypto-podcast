#!/usr/bin/env python3
"""Cycle 8 (2026-12-22 noon) self-learning visual templates — engine v2.8 opt-in library.

Self-contained and additive: no production module imports this file, and no
existing function signature or production builder is changed.

Exports (formalized from /workspace/daily_evolution/20261222_13/, Pass 2 cut):
  - v2_expectation_flip     : "大家的直覺" vs "鏈上的現實" split-flap card. Both cards show
                              the common belief, then the right card flips in 0.46s at
                              t=1.88s (identical-card hold 0.32s <= 0.35s, aligned to the
                              voice turn 「結果」) (How Money Works x ColdFusion x 邦妮).
  - v2_stablecoin_ebb_tide  : BTC price vs stablecoin supply dual-lane ebb-tide chart on one
                              2026 weekly timeline, dashed "dip-buying ammo should pile up"
                              ghost path, Pass 2 continuous sub-segment interpolation (the
                              line head is an exact float index every frame, never snapped to
                              integer data points) and right-panel KPI readouts that fade in
                              directly at their final values (-53.2%, -$334億), no count-up
                              (一起學投資 x PolyMatter x 腦哥 Chill塊鏈).
  - render_laomo_desk_v8    : physical-bezel Laomo desk (same geometry as v6/v7) whose TV KPI
                              is locked to the final value from the first visible frame,
                              retiring the roll-up from 0. Pair with LAOMO_EXPLAIN_CLIP
                              (explain-grey.mp4, hands do not cover the TV text).
  - LAOMO_VOICE_V8          : Laomo calm slow-speech spec — Edge-TTS rate -8%, pitch +0Hz (channel rule),
                              sentence-final pause 0.18s. RETIRES the too-fast rate +18%.
  - carried from v2.7       : v2_macro_contagion, v2_leverage_decay, v2_orderflow_ledger,
                              v2_hidden_mechanism, v2_timeline_domino, v2_psychology_gauge,
                              v2_evidence_board (KPI lock), v2_kpi_slam.

HTML scenes are rendered by render_evolution_v8.mjs (loads scenes_evolution_v8.html).
Status: Cycle 8 Pass 1 videoReview 6.5/10 -> Pass 2 7.6/10 (above the Cycle 7 7.5/10
baseline and the >= 7.0 merge bar). Archived as an opt-in library; production builders
are not rewired.

CLI smoke render:
  python3 -m video_engine_v2.evolution_templates_v8 --out-dir /tmp/evo_v8_smoke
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
SCENES_HTML = HERE / "scenes_evolution_v8.html"
RENDERER = HERE / "render_evolution_v8.mjs"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
DEFAULT_LAOMO_CLIP = REPO / "assets/laomo_v2/clips/point-screen-grey.mp4"
LAOMO_EXPLAIN_CLIP = REPO / "assets/laomo_v2/clips/explain-grey.mp4"

# Laomo calm, measured delivery (channel rule: slow Laomo analysis down).
# Opt-in spec for evolution/episode builders; production TTS code is untouched.
LAOMO_VOICE_V8 = {
    "rate": "-8%",
    "pitch": "+0Hz",
    "pause_after": 0.18,
    "replaces_rate": "+18%",
    "note": "老莫沉穩慢速語速：rate -8% + 句尾 0.18s 停頓，取代過快的 +18%",
}

V8_HTML_SCENES = {
    "v2_expectation_flip": "Common-belief vs on-chain reality split-flap flip card (0.32s identical hold)",
    "v2_stablecoin_ebb_tide": "BTC vs stablecoin dual-lane ebb-tide chart, continuous sub-segment reveal, final-value KPI fade-in",
}

RETIRED_V8 = [
    "Laomo TTS rate +18% (replaced by LAOMO_VOICE_V8 rate -8% + 0.18s sentence-final pause)",
    "Laomo TV KPI roll-up from 0 (replaced by final-value lock from the first visible frame)",
]

HTML_TEMPLATES = (
    "v2_expectation_flip",
    "v2_stablecoin_ebb_tide",
    "v2_macro_contagion",
    "v2_leverage_decay",
    "v2_orderflow_ledger",
    "v2_hidden_mechanism",
    "v2_timeline_domino",
    "v2_psychology_gauge",
    "v2_evidence_board",
    "v2_kpi_slam",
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


def render_laomo_desk_v8(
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
    """Cycle 8 v2.8: TV KPI locked to the final value from the first visible frame (no roll-up from 0).
    Cycle 5/6 Millimeter-calibrated perspective-warped TV desk over native 30fps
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
            val = int(round(tv_kpi_val))  # Cycle 8: lock final KPI from first visible frame (Cycle 7 Pass 1 lesson)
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
    """Render opt-in v2.8 HTML template jobs at 30fps.

    Each job: {"scene": one of HTML_TEMPLATES, "dur": float,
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
    wd = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="evo_v8_"))
    wd.mkdir(parents=True, exist_ok=True)
    mp = wd / "evolution_v8_manifest.json"
    tp = wd / "evolution_v8_timeline.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tp.write_text(json.dumps({"fps": 30}), encoding="utf-8")
    subprocess.run(["node", str(RENDERER), str(mp), str(tp), str(REPO / "assets/vtuber_v2")], check=True)
    return [Path(m["out"]) for m in manifest]


def _smoke(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    render_html_templates([
        {"id": "flip", "scene": "v2_expectation_flip", "dur": 3.4, "out": out_dir / "expectation_flip.mp4",
         "params": {"chapter_idx": 1, "headline": "跌深了，場邊的抄底彈藥應該變多？", "tag": "EXPECTATION FLIP"}},
        {"id": "ebb", "scene": "v2_stablecoin_ebb_tide", "dur": 4.0, "out": out_dir / "stablecoin_ebb_tide.mp4",
         "params": {"chapter_idx": 2, "headline": "退潮圖：比特幣腰斬，穩定幣卻沒有變多", "tag": "STABLECOIN EBB TIDE"}},
        {"id": "board", "scene": "v2_evidence_board", "dur": 2.9, "out": out_dir / "evidence_board.mp4",
         "params": {"chapter_idx": 3, "photo_path": "assets/btc_eth_2027_bottom/btc_eth_extreme_fear_dawn.jpg",
                    "photo_tag": "EVIDENCE #08 // 資金離場", "photo_caption": "贖回美元後，資金離開加密市場",
                    "kicker": "OFF-RAMP // 穩定幣贖回", "headline": "恐懼還在・子彈先走了",
                    "kpi_num": 12, "kpi_prefix": "", "kpi_unit": " / 100", "stamp": "EXTREME FEAR"}},
        {"id": "contagion", "scene": "v2_macro_contagion", "dur": 3.0, "out": out_dir / "macro_contagion.mp4",
         "params": {"chapter_idx": 1}},
    ], work_dir=out_dir)
    render_laomo_desk_v8(LAOMO_EXPLAIN_CLIP, out_dir / "laomo_desk_v8.mp4", 3.0,
                         tv_kpi_val=334.0, tv_kpi_prefix="-$", tv_kpi_unit="億")
    print("smoke ok ->", out_dir)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=Path, required=True)
    _smoke(ap.parse_args().out_dir)
