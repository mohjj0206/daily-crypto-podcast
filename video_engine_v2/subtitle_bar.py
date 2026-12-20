"""Speaker-pill dual-track Arabic-numeral subtitle bar & fast NumPy alpha compositing."""
from __future__ import annotations

from typing import Literal
import numpy as np
from PIL import Image, ImageDraw, ImageFont

Speaker = Literal["cat", "dog"]

SPEAKER_STYLE = {
    "cat": {
        "label": "以太喵",
        "pill_bg": (91, 82, 229, 250),
        "pill_border": (165, 160, 255, 255),
        "pill_fg": (255, 255, 255, 255),
    },
    "dog": {
        "label": "比特汪",
        "pill_bg": (238, 158, 28, 250),
        "pill_border": (255, 224, 140, 255),
        "pill_fg": (18, 20, 32, 255),
    },
}


def wrap_subtitle_lines(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    if font.getlength(text) <= max_width:
        return [text]
    mid = len(text) // 2
    best_idx = -1
    best_dist = 999
    for i, ch in enumerate(text):
        if ch in "，、。！？：；—－ ":
            dist = abs(i - mid)
            if dist < best_dist and 4 <= i <= len(text) - 4:
                best_dist = dist
                best_idx = i
    if best_idx != -1:
        l1 = text[: best_idx + 1].strip()
        l2 = text[best_idx + 1 :].strip()
        if font.getlength(l1) <= max_width and font.getlength(l2) <= max_width:
            return [l1, l2]
    lines: list[str] = []
    cur = ""
    for ch in text:
        if font.getlength(cur + ch) <= max_width:
            cur += ch
        else:
            if cur:
                lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines[:2]


def build_subtitle_overlay(
    w: int,
    h: int,
    speaker: Speaker,
    display_text: str,
    font_bold_path: str,
) -> Image.Image:
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    st = SPEAKER_STYLE[speaker]
    f_pill = ImageFont.truetype(font_bold_path, 28)
    f_sub = ImageFont.truetype(font_bold_path, 38)

    pill_text = st["label"]
    p_bb = d.textbbox((0, 0), pill_text, font=f_pill)
    pill_w = (p_bb[2] - p_bb[0]) + 40
    pill_h = 48

    max_text_w = w - 340
    lines = wrap_subtitle_lines(display_text, f_sub, max_text_w)
    line_heights = [d.textbbox((0, 0), ln, font=f_sub)[3] - d.textbbox((0, 0), ln, font=f_sub)[1] for ln in lines]
    line_widths = [int(f_sub.getlength(ln)) for ln in lines]
    text_block_w = max(line_widths) if line_widths else 0
    text_block_h = sum(line_heights) + (10 if len(lines) > 1 else 0)

    pad_x, pad_y, gap = 28, 18, 22
    box_w = min(w - 110, pad_x * 2 + pill_w + gap + text_block_w)
    box_h = max(pill_h + 24, text_block_h + pad_y * 2)

    bx1 = (w - box_w) // 2
    by2 = h - 34
    by1 = by2 - box_h
    bx2 = bx1 + box_w

    d.rounded_rectangle(
        [bx1, by1, bx2, by2],
        radius=18,
        fill=(10, 14, 26, 224),
        outline=(*st["pill_bg"][:3], 175),
        width=2,
    )
    px1 = bx1 + pad_x
    py1 = by1 + (box_h - pill_h) // 2
    d.rounded_rectangle(
        [px1, py1, px1 + pill_w, py1 + pill_h],
        radius=12,
        fill=st["pill_bg"],
        outline=st["pill_border"],
        width=2,
    )
    d.text((px1 + 20, py1 + 7), pill_text, font=f_pill, fill=st["pill_fg"])

    tx = px1 + pill_w + gap
    ty = by1 + (box_h - text_block_h) // 2 - 4
    for ln, lh in zip(lines, line_heights):
        d.text((tx + 2, ty + 2), ln, font=f_sub, fill=(0, 0, 0, 180))
        d.text((tx, ty), ln, font=f_sub, fill=(255, 255, 255, 255))
        ty += lh + 10

    return overlay


def precompute_overlay_blend(overlay_rgba: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    """Return (fg_rgb_float, alpha_float) for ultra-fast per-frame NumPy compositing."""
    arr = np.asarray(overlay_rgba, dtype=np.float32)
    alpha = arr[:, :, 3:4] / 255.0
    fg = arr[:, :, :3] * alpha
    return fg, (1.0 - alpha)


def blend_overlay_np(bg_rgb: np.ndarray, fg_premult: np.ndarray, inv_alpha: np.ndarray) -> np.ndarray:
    """Composite pre-multiplied RGBA overlay onto uint8 RGB frame in ~2ms."""
    return np.clip(bg_rgb.astype(np.float32) * inv_alpha + fg_premult, 0, 255).astype(np.uint8)
