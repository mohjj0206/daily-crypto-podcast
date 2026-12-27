"""Upgraded 30fps Studio Visual Renderers & CJK Text-Wrapping Utilities (Engine v2.9).

Provides:
  - CJK-aware text wrapping & auto-fit helpers (zero text overflow in callout cards)
  - NaN-safe SFX envelope generator (shared across all 7 series)
  - 喵懂幣圈 (miaodong_crypto) comedic couplet studio renderer (以太喵 solo, steady torso)
  - 名人訪談 · 喵解讀 (celebrity_interview_meow) Template 2/3 renderer (以太喵 right column)
  - 比特汪開講 (bitdog_talks) 30fps BitDog stage renderer
  - 幣圈週報 (crypto_weekly) 4-chapter weekly dashboard renderer
"""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
FONT_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def resolve_cjk_font(font_path: str | None = None) -> str:
    if font_path and Path(font_path).exists():
        return font_path
    for cand in FONT_CANDIDATES:
        if Path(cand).exists():
            return cand
    return ""


def load_font(font_path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    fp = resolve_cjk_font(font_path)
    if fp:
        try:
            return ImageFont.truetype(fp, max(10, int(size)))
        except OSError:
            pass
    return ImageFont.load_default()


def wrap_cjk_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    """Greedy character/token wrapper that works cleanly for CJK + ASCII mixed strings."""
    if not text:
        return [""]
    lines: list[str] = []
    for para in text.splitlines() or [text]:
        cur = ""
        for ch in para:
            cand = cur + ch
            bbox = draw.textbbox((0, 0), cand, font=font)
            if (bbox[2] - bbox[0]) <= max_width or not cur:
                cur = cand
            else:
                lines.append(cur.rstrip())
                cur = ch.lstrip() if ch == " " else ch
        if cur:
            lines.append(cur.rstrip())
    return lines or [""]


def fit_wrapped_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_path: str | None,
    max_width: int,
    max_height: int,
    start_size: int = 30,
    min_size: int = 16,
    max_lines: int = 3,
    line_spacing: float = 1.24,
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, list[str], int]:
    """Find the largest font size in [min_size, start_size] that fits inside (max_width, max_height)."""
    best_font = load_font(font_path, min_size)
    best_lines = [text]
    best_line_h = int(min_size * line_spacing)

    for sz in range(start_size, min_size - 1, -2):
        f = load_font(font_path, sz)
        lines = wrap_cjk_text(draw, text, f, max_width)
        line_h = max(sz + 4, int(round(sz * line_spacing)))
        total_h = len(lines) * line_h
        max_w_actual = max((draw.textbbox((0, 0), ln, font=f)[2] - draw.textbbox((0, 0), ln, font=f)[0]) for ln in lines)
        best_font, best_lines, best_line_h = f, lines, line_h
        if len(lines) <= max_lines and total_h <= max_height and max_w_actual <= max_width:
            return f, lines, line_h

    # Truncate cleanly with ellipsis if still exceeding max_lines
    if len(best_lines) > max_lines:
        kept = best_lines[:max_lines]
        last = kept[-1]
        while len(last) > 1:
            cand = last[:-1] + "…"
            if (draw.textbbox((0, 0), cand, font=best_font)[2] - draw.textbbox((0, 0), cand, font=best_font)[0]) <= max_width:
                kept[-1] = cand
                break
            last = last[:-1]
        best_lines = kept
    return best_font, best_lines, best_line_h


def draw_fitted_text_box(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    text: str,
    font_path: str | None,
    fill: tuple[int, int, int] = (255, 255, 255),
    start_size: int = 28,
    min_size: int = 16,
    max_lines: int = 3,
    valign: str = "middle",
) -> list[str]:
    """Render wrapped, auto-fitted text strictly within box=(x1, y1, x2, y2)."""
    x1, y1, x2, y2 = box
    max_w = max(20, x2 - x1)
    max_h = max(20, y2 - y1)
    font, lines, line_h = fit_wrapped_text(
        draw, text, font_path, max_w, max_h,
        start_size=start_size, min_size=min_size, max_lines=max_lines,
    )
    total_h = len(lines) * line_h
    if valign == "middle":
        cur_y = y1 + max(0, (max_h - total_h) // 2)
    else:
        cur_y = y1
    for ln in lines:
        draw.text((x1, cur_y), ln, font=font, fill=fill)
        cur_y += line_h
    return lines


def nan_safe_envelope(
    samples: np.ndarray,
    attack_s: float = 0.015,
    release_s: float = 0.05,
    sr: int = 48000,
) -> np.ndarray:
    """Apply smooth attack/release envelope without ever producing NaN/Inf on short buffers."""
    arr = np.asarray(samples, dtype=np.float32)
    n = arr.size
    if n == 0:
        return arr.copy()
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    a = min(max(0, int(round(attack_s * sr))), n)
    r = min(max(0, int(round(release_s * sr))), n)
    env = np.ones(n, dtype=np.float32)
    if a > 1:
        env[:a] = np.linspace(0.0, 1.0, a, dtype=np.float32)
    elif a == 1:
        env[0] = 0.0
    if r > 1:
        env[-r:] *= np.linspace(1.0, 0.0, r, dtype=np.float32)
    elif r == 1:
        env[-1] = 0.0
    out = arr * env
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)


def _base_dark_grid(accent: tuple[int, int, int] = (242, 153, 74)) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), (10, 15, 26))
    d = ImageDraw.Draw(img)
    for gx in range(0, W, 80):
        d.line((gx, 0, gx, H), fill=(18, 26, 44), width=1)
    for gy in range(0, H, 80):
        d.line((0, gy, W, gy), fill=(18, 26, 44), width=1)
    d.rectangle((0, 0, W, 6), fill=accent)
    return img, d


def _paste_fit(canvas: Image.Image, src: Image.Image | None, box: tuple[int, int, int, int], placeholder_label: str, font_path: str | None) -> None:
    x1, y1, x2, y2 = box
    d = ImageDraw.Draw(canvas)
    if src is None:
        d.rounded_rectangle(box, radius=18, fill=(22, 31, 48), outline=(56, 189, 248), width=3)
        draw_fitted_text_box(d, (x1 + 24, y1 + 24, x2 - 24, y2 - 24), placeholder_label, font_path, fill=(148, 163, 184), start_size=28)
        return
    bw, bh = x2 - x1, y2 - y1
    scale = max(bw / max(1, src.width), bh / max(1, src.height))
    nw, nh = int(src.width * scale), int(src.height * scale)
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
    cx = (nw - bw) // 2
    cy = (nh - bh) // 2
    cropped = resized.crop((cx, cy, cx + bw, cy + bh))
    canvas.paste(cropped, (x1, y1))


def render_miaodong_couplet_studio_frame(
    title: str,
    subtitle: str,
    couplets: dict[str, str],
    vtuber_img: Image.Image | None = None,
    font_path: str | None = None,
) -> np.ndarray:
    """Render 1920x1080 喵懂幣圈 v3 comedic studio with topic-tailored Chinese couplets.

    Couplets (上聯/下聯/橫批) are purely visual studio decor — never read aloud in script.
    """
    img, d = _base_dark_grid(accent=(220, 38, 38))
    # Warm studio backdrop glow
    d.rounded_rectangle((170, 128, W - 170, 910), radius=26, fill=(18, 24, 38), outline=(245, 158, 11), width=3)

    # Top horizontal banner (橫批)
    top_text = couplets.get("top", "喵懂幣圈").strip()
    d.rounded_rectangle((690, 26, 1230, 106), radius=14, fill=(185, 28, 28), outline=(250, 204, 21), width=4)
    d.text((960, 66), top_text, font=load_font(font_path, 44), fill=(254, 240, 138), anchor="mm")

    # Left vertical couplet (下聯) and Right vertical couplet (上聯)
    for x1, x2, key in ((34, 136, "left"), (W - 136, W - 34, "right")):
        d.rounded_rectangle((x1, 148, x2, 892), radius=14, fill=(185, 28, 28), outline=(250, 204, 21), width=4)
        chars = list(couplets.get(key, "").strip())
        if chars:
            step = min(84, 680 // max(1, len(chars)))
            start_y = 180 + max(0, (680 - step * len(chars)) // 2)
            f_c = load_font(font_path, min(46, max(28, step - 14)))
            for idx, ch in enumerate(chars):
                d.text(((x1 + x2) // 2, start_y + idx * step + step // 2), ch, font=f_c, fill=(254, 240, 138), anchor="mm")

    # Center studio stage: left info/chart panel + right 以太喵 30fps VTuber host
    d.rounded_rectangle((204, 162, 1040, 876), radius=20, fill=(15, 23, 42), outline=(56, 189, 248), width=3)
    d.rounded_rectangle((232, 190, 440, 238), radius=12, fill=(242, 153, 74))
    d.text((336, 214), "喵懂幣圈 v3", font=load_font(font_path, 26), fill=(15, 23, 42), anchor="mm")
    draw_fitted_text_box(d, (232, 266, 1012, 840), title, font_path, fill=(248, 250, 252), start_size=52, min_size=28, max_lines=5)

    _paste_fit(img, vtuber_img, (1076, 162, 1716, 876), "以太喵 30fps 棚拍主講（穩軀幹・零音波）", font_path)
    d.rounded_rectangle((1076, 162, 1716, 876), radius=20, outline=(245, 158, 11), width=4)

    # Bottom clean Arabic-numeral subtitle bar
    d.rounded_rectangle((170, 932, W - 170, 1048), radius=18, fill=(8, 12, 22), outline=(71, 85, 105), width=2)
    draw_fitted_text_box(d, (206, 944, W - 206, 1036), subtitle, font_path, fill=(255, 255, 255), start_size=36, min_size=22, max_lines=2)
    return np.asarray(img)


def render_celebrity_interview_frame(
    headline: str,
    guest_credit: str,
    impact_summary: str,
    bilingual_zh: str,
    bilingual_en: str = "",
    vtuber_img: Image.Image | None = None,
    interview_img: Image.Image | None = None,
    chapter_label: str = "實際影響拆解",
    font_path: str | None = None,
) -> np.ndarray:
    """Render 1920x1080 名人訪談 · 喵解讀 (Template 2 upgraded with 30fps 以太喵 right column)."""
    img, d = _base_dark_grid(accent=(250, 204, 21))

    # Left column: kicker, white+gold headline, impact/guardrail summary
    d.text((72, 54), "名人訪談 · 喵解讀  |  FACT-CHECKED BREAKDOWN", font=load_font(font_path, 24), fill=(148, 163, 184))
    draw_fitted_text_box(d, (72, 102, 740, 380), headline, font_path, fill=(255, 255, 255), start_size=50, min_size=28, max_lines=4)
    d.rectangle((72, 396, 220, 404), fill=(250, 204, 21))

    d.rounded_rectangle((72, 430, 740, 840), radius=18, fill=(18, 27, 45), outline=(71, 85, 105), width=2)
    d.text((100, 454), "對幣圈的實際影響（事實護欄）", font=load_font(font_path, 26), fill=(250, 204, 21))
    draw_fitted_text_box(d, (100, 498, 712, 814), impact_summary, font_path, fill=(226, 232, 240), start_size=28, min_size=18, max_lines=7)

    # Center interview frame (REC + source credit)
    _paste_fit(img, interview_img, (776, 110, 1396, 600), f"原始訪談畫面\n{guest_credit}", font_path)
    d.rounded_rectangle((776, 110, 1396, 600), radius=14, outline=(250, 204, 21), width=3)
    d.rounded_rectangle((796, 126, 1120, 164), radius=8, fill=(15, 23, 42))
    d.text((812, 134), f"● REC · {guest_credit[:24]}", font=load_font(font_path, 20), fill=(248, 113, 113))

    # Right column: dedicated 30fps 以太喵 commentary panel
    _paste_fit(img, vtuber_img, (1426, 110, 1856, 840), "以太喵 30fps\n棚拍解說欄", font_path)
    d.rounded_rectangle((1426, 110, 1856, 840), radius=18, outline=(56, 189, 248), width=3)

    # Bottom bilingual subtitle bar + chapter indicator
    d.rounded_rectangle((72, 868, 1856, 1022), radius=16, fill=(8, 12, 22), outline=(250, 204, 21), width=2)
    d.rectangle((90, 888, 98, 1002), fill=(250, 204, 21))
    if bilingual_en:
        draw_fitted_text_box(d, (118, 878, 1824, 922), bilingual_en, font_path, fill=(148, 163, 184), start_size=22, min_size=14, max_lines=1)
        draw_fitted_text_box(d, (118, 926, 1824, 1012), bilingual_zh, font_path, fill=(254, 240, 138), start_size=36, min_size=22, max_lines=2)
    else:
        draw_fitted_text_box(d, (118, 886, 1824, 1004), bilingual_zh, font_path, fill=(254, 240, 138), start_size=38, min_size=24, max_lines=2)

    d.rectangle((72, 1044, 1856, 1054), fill=(30, 41, 59))
    d.rectangle((72, 1044, 720, 1054), fill=(250, 204, 21))
    d.text((72, 1056), f"📌 {chapter_label}", font=load_font(font_path, 18), fill=(148, 163, 184))
    return np.asarray(img)


def render_bitdog_talks_stage_frame(
    headline: str,
    kpi_pill: str,
    subtitle: str,
    credit: str = "Source: On-Chain & Macro Data",
    vtuber_img: Image.Image | None = None,
    font_path: str | None = None,
) -> np.ndarray:
    """Render 1920x1080 比特汪開講 stage with 30fps BitDog VTuber & crisp KPI callout."""
    img, d = _base_dark_grid(accent=(245, 158, 11))

    # Top-left source credit
    d.rounded_rectangle((48, 34, 520, 78), radius=10, fill=(15, 23, 42), outline=(71, 85, 105), width=2)
    d.text((66, 44), credit[:38], font=load_font(font_path, 22), fill=(203, 213, 225))

    # Left stage: BitDog 30fps VTuber
    _paste_fit(img, vtuber_img, (48, 104, 860, 880), "比特汪 30fps 單人主講\n(dog_solo_*.mp4)", font_path)
    d.rounded_rectangle((48, 104, 860, 880), radius=22, outline=(245, 158, 11), width=4)

    # Right stage: headline + high-contrast verdict KPI pill
    d.rounded_rectangle((896, 104, 1872, 880), radius=22, fill=(16, 24, 40), outline=(56, 189, 248), width=3)
    d.rounded_rectangle((932, 140, 1180, 194), radius=12, fill=(245, 158, 11))
    d.text((1056, 167), "比特汪開講", font=load_font(font_path, 30), fill=(15, 23, 42), anchor="mm")
    draw_fitted_text_box(d, (932, 226, 1836, 620), headline, font_path, fill=(248, 250, 252), start_size=54, min_size=28, max_lines=5)

    d.rounded_rectangle((932, 668, 1836, 824), radius=18, fill=(30, 41, 59), outline=(250, 204, 21), width=3)
    draw_fitted_text_box(d, (960, 688, 1808, 804), kpi_pill, font_path, fill=(254, 240, 138), start_size=38, min_size=22, max_lines=2)

    # Bottom single-line Arabic-numeral subtitle + BitDog corner badge
    d.rounded_rectangle((48, 916, 1736, 1040), radius=16, fill=(8, 12, 22), outline=(71, 85, 105), width=2)
    draw_fitted_text_box(d, (80, 932, 1704, 1024), subtitle, font_path, fill=(255, 255, 255), start_size=38, min_size=22, max_lines=2)
    d.ellipse((1764, 918, 1872, 1026), fill=(245, 158, 11), outline=(254, 240, 138), width=4)
    d.text((1818, 972), "汪", font=load_font(font_path, 44), fill=(15, 23, 42), anchor="mm")
    return np.asarray(img)


def render_weekly_report_dashboard_frame(
    week_label: str,
    chapter_title: str,
    metrics: Sequence[tuple[str, str, str]],
    subtitle: str,
    dual_vtuber_img: Image.Image | None = None,
    font_path: str | None = None,
) -> np.ndarray:
    """Render 1920x1080 幣圈週報 4-chapter dashboard with 30fps 以太喵×比特汪 dual-host frame."""
    img, d = _base_dark_grid(accent=(56, 189, 248))

    d.rounded_rectangle((56, 36, 460, 90), radius=14, fill=(56, 189, 248))
    d.text((258, 63), f"幣圈週報 · {week_label}", font=load_font(font_path, 28), fill=(15, 23, 42), anchor="mm")
    draw_fitted_text_box(d, (490, 34, 1860, 94), chapter_title, font_path, fill=(248, 250, 252), start_size=40, min_size=24, max_lines=1)

    # Top-left: 3 KPI metric cards (locked final values, zero random jitter)
    cards = list(metrics[:3])
    if cards:
        gap = 20
        cw = (1140 - gap * (len(cards) - 1)) // len(cards)
        for idx, (label, val, note) in enumerate(cards):
            cx = 56 + idx * (cw + gap)
            d.rounded_rectangle((cx, 124, cx + cw, 380), radius=18, fill=(18, 27, 45), outline=(56, 189, 248) if idx == 0 else (242, 153, 74), width=3)
            draw_fitted_text_box(d, (cx + 20, 142, cx + cw - 20, 194), label, font_path, fill=(148, 163, 184), start_size=24, min_size=16, max_lines=1)
            draw_fitted_text_box(d, (cx + 20, 206, cx + cw - 20, 296), val, font_path, fill=(254, 240, 138), start_size=46, min_size=26, max_lines=1)
            draw_fitted_text_box(d, (cx + 20, 304, cx + cw - 20, 366), note, font_path, fill=(203, 213, 225), start_size=22, min_size=14, max_lines=2)

    # Bottom-left: 4-chapter weekly progress bar
    chapters = ("01 上週大事", "02 鏈上數據", "03 ETF 資金流", "04 下週展望")
    for idx, ch in enumerate(chapters):
        cx = 56 + idx * 290
        active = idx == 0
        d.rounded_rectangle((cx, 412, cx + 272, 476), radius=12, fill=(242, 153, 74) if active else (24, 34, 54), outline=(71, 85, 105), width=2)
        d.text((cx + 136, 444), ch, font=load_font(font_path, 24), fill=(15, 23, 42) if active else (203, 213, 225), anchor="mm")

    d.rounded_rectangle((56, 504, 1196, 888), radius=20, fill=(14, 21, 36), outline=(71, 85, 105), width=2)
    draw_fitted_text_box(d, (88, 536, 1164, 856), "v2.9 動態圖表槽位（支援 v2_zoom_out_reveal / v2_fund_divergence_bars / v2_stablecoin_ebb_tide）", font_path, fill=(148, 163, 184), start_size=30, min_size=18, max_lines=3)

    # Right column: 30fps 以太喵 × 比特汪 dual-host frame
    _paste_fit(img, dual_vtuber_img, (1228, 124, 1864, 888), "以太喵 × 比特汪\n30fps 雙主播互動", font_path)
    d.rounded_rectangle((1228, 124, 1864, 888), radius=20, outline=(242, 153, 74), width=4)

    # Bottom subtitle bar
    d.rounded_rectangle((56, 918, 1864, 1044), radius=16, fill=(8, 12, 22), outline=(71, 85, 105), width=2)
    draw_fitted_text_box(d, (88, 932, 1832, 1030), subtitle, font_path, fill=(255, 255, 255), start_size=36, min_size=22, max_lines=2)
    return np.asarray(img)
