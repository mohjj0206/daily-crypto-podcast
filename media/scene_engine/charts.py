"""圖表與關鍵數字幕繪製（PIL，1920x1080，淺底高對比）。

版式鐵則：
- 標籤／來源字一律在底部字幕保留區（下 18%）上方，字幕區保持乾淨。
- 最大 3 個數字為主、字級大；highlight 系列用強調色，其餘弱化。
- 字型用系統 Noto CJK，找不到 fallback 並以 logging 記錄。

強調動畫：render_chart_frames 產出 <=2 秒快速亮起的 PNG 幀序列。
coordinator 用法（ffmpeg）：
    ffmpeg -framerate {fps} -i frame_%03d.png -vf tpad=stop_mode=clone:stop_duration={hold} ...
或先把幀序列編成短片再 concat 靜止尾幀；frames.json 記錄 fps 與幀數。
"""
from __future__ import annotations

import json
import logging
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

WIDTH, HEIGHT = 1920, 1080
SUBTITLE_ZONE_TOP = int(HEIGHT * 0.82)   # 下 18% 字幕保留區
BG = (247, 245, 239)
INK = (20, 33, 61)
MUTED = (110, 118, 135)
ACCENT = (228, 87, 46)       # highlight 橘
TEAL = (14, 124, 123)
BAR_MUTED = (168, 182, 196)
UP = (27, 138, 75)
DOWN = (192, 57, 43)

_FONT_CANDIDATES_BOLD = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
)
_FONT_CANDIDATES_REGULAR = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)
_font_path_cache: dict[bool, str | None] = {}
_font_index_cache: dict[str, int] = {}


def _tc_index(path: str) -> int:
    """TTC 內找繁中（TC）字面 index，避免用到 JP 字形變體。"""
    if path not in _font_index_cache:
        index = 0
        if path.lower().endswith(".ttc"):
            for i in range(10):
                try:
                    name = ImageFont.truetype(path, 20, index=i).getname()[0]
                except OSError:
                    break
                if name.endswith(" TC"):
                    index = i
                    break
        _font_index_cache[path] = index
    return _font_index_cache[path]


def _find_font_path(bold: bool) -> str | None:
    if bold in _font_path_cache:
        return _font_path_cache[bold]
    candidates = _FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REGULAR
    found = next((p for p in candidates if Path(p).exists()), None)
    if found is None:
        try:
            query = "Noto Sans CJK TC:bold" if bold else "Noto Sans CJK TC"
            out = subprocess.run(["fc-match", "-f", "%{file}", query],
                                 capture_output=True, text=True, timeout=5)
            if out.returncode == 0 and Path(out.stdout.strip()).exists():
                found = out.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    if found is None:
        logger.warning("scene_engine.charts: Noto CJK font not found, "
                       "falling back to PIL default font (bold=%s)", bold)
    _font_path_cache[bold] = found
    return found


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = _find_font_path(bold)
    if path:
        try:
            return ImageFont.truetype(path, size, index=_tc_index(path))
        except OSError:
            logger.warning("scene_engine.charts: cannot load font %s", path)
    return ImageFont.load_default(size=size)


def _fit_font(draw: ImageDraw.ImageDraw, text: str, max_width: int,
              start_size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    size = start_size
    while size > 24:
        font = _font(size, bold)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size = int(size * 0.9)
    return _font(24, bold)


def _canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    # 字幕保留區分隔線（區內不放任何標籤）
    draw.line([(80, SUBTITLE_ZONE_TOP), (WIDTH - 80, SUBTITLE_ZONE_TOP)],
              fill=(214, 210, 198), width=2)
    return img, draw


def _header(draw, title: str, source_note: str) -> None:
    draw.rectangle([80, 64, 96, 150], fill=ACCENT)
    font = _fit_font(draw, title, WIDTH - 260, 76)
    draw.text((124, 62), title, font=font, fill=INK)
    if source_note:
        draw.text((82, SUBTITLE_ZONE_TOP - 52), source_note,
                  font=_font(30), fill=MUTED)


def _blend(color, bg, factor: float):
    return tuple(int(bg[i] + (color[i] - bg[i]) * factor) for i in range(3))


def _draw_bars(draw, series: list[dict], emphasis: float) -> None:
    """水平長條（bar_compare / amount_compare 共用）。"""
    series = series[:5]
    if not series:
        return
    values = [float(s.get("value") or 0) for s in series]
    has_negative = any(v < 0 for v in values)
    label_x, bar_left, bar_right = 80, 520, 1480
    top, bottom = 240, SUBTITLE_ZONE_TOP - 110
    row_h = (bottom - top) / len(series)
    bar_h = min(120, row_h * 0.58)
    max_abs = max(abs(v) for v in values) or 1.0
    zero_x = (bar_left + bar_right) // 2 if has_negative else bar_left
    span = (bar_right - zero_x) if has_negative else (bar_right - bar_left)
    if has_negative:
        draw.line([(zero_x, top - 10), (zero_x, bottom)], fill=MUTED, width=3)
    for i, item in enumerate(series):
        value = values[i]
        cy = top + row_h * i + row_h / 2
        highlight = bool(item.get("highlight"))
        label_font = _fit_font(draw, str(item.get("label", "")), 400, 52,
                               bold=highlight)
        draw.text((label_x, cy), str(item.get("label", "")), font=label_font,
                  fill=INK if highlight else MUTED, anchor="lm")
        width = max(36.0, abs(value) / max_abs * span)
        if highlight:
            width *= 0.25 + 0.75 * emphasis
        if value >= 0:
            x0, x1 = zero_x, zero_x + width
            color = UP if has_negative else (ACCENT if highlight else TEAL)
        else:
            x0, x1 = zero_x - width, zero_x
            color = DOWN
        if not highlight:
            color = _blend(color, BG, 0.45 + 0.55 * emphasis) \
                if emphasis < 1 else color
            if not has_negative:
                color = BAR_MUTED if emphasis >= 1 else _blend(BAR_MUTED, BG, 0.6)
        draw.rounded_rectangle([x0, cy - bar_h / 2, x1, cy + bar_h / 2],
                               radius=14, fill=color)
        display = str(item.get("display") or value)
        display_font = _fit_font(draw, display, 380, 64 if highlight else 52)
        if value >= 0:
            draw.text((min(x1 + 28, WIDTH - 420), cy), display,
                      font=display_font, fill=INK, anchor="lm")
        else:
            draw.text((max(x0 - 28, 440), cy), display,
                      font=display_font, fill=DOWN, anchor="rm")


def _draw_price_change(draw, series: list[dict], emphasis: float) -> None:
    series = series[:3]
    if not series:
        return
    top, bottom = 250, SUBTITLE_ZONE_TOP - 110
    row_h = (bottom - top) / len(series)
    for i, item in enumerate(series):
        cy = top + row_h * i + row_h / 2
        highlight = bool(item.get("highlight"))
        label = str(item.get("label", ""))
        draw.text((120, cy - 70), label, font=_font(54, bold=highlight),
                  fill=INK if highlight else MUTED, anchor="lm")
        display = str(item.get("display") or item.get("value") or "")
        price_font = _fit_font(draw, display, 1050, 150 if highlight else 110)
        color = INK if highlight else _blend(INK, BG, 0.45 + 0.55 * emphasis)
        draw.text((120, cy + 55), display, font=price_font, fill=color,
                  anchor="lm")
        pct = item.get("pct")
        if pct is not None:
            pct_display = str(item.get("pct_display") or f"{float(pct):+g}%")
            chip_color = UP if float(pct) >= 0 else DOWN
            chip_font = _font(72, bold=True)
            chip_w = draw.textlength(pct_display, font=chip_font) + 64
            chip_x1 = WIDTH - 120
            chip_x0 = chip_x1 - chip_w
            scale = 0.7 + 0.3 * emphasis if highlight else 1.0
            chip_h = 118 * scale
            draw.rounded_rectangle(
                [chip_x0, cy - chip_h / 2, chip_x1, cy + chip_h / 2],
                radius=24, fill=chip_color)
            draw.text(((chip_x0 + chip_x1) / 2, cy), pct_display,
                      font=chip_font, fill=(255, 255, 255), anchor="mm")


_GAUGE_ZONES = ((0, 25, DOWN, "極度恐懼"), (25, 45, (230, 126, 34), "恐懼"),
                (45, 55, (241, 196, 15), "中性"), (55, 75, (120, 190, 90), "貪婪"),
                (75, 100, UP, "極度貪婪"))


def _draw_gauge(draw, series: list[dict], emphasis: float) -> None:
    if not series:
        return
    item = series[0]
    value = max(0.0, min(100.0, float(item.get("value") or 0)))
    cx, cy, radius = WIDTH // 2, 660, 430
    width = 120
    for lo, hi, color, _name in _GAUGE_ZONES:
        start = 180 + lo * 1.8
        end = 180 + hi * 1.8
        draw.arc([cx - radius, cy - radius, cx + radius, cy + radius],
                 start=start, end=end, fill=color, width=width)
    for tick in (0, 25, 50, 75, 100):
        angle = math.radians(180 + tick * 1.8)
        tx = cx + (radius + 105) * math.cos(angle)
        ty = cy + (radius + 105) * math.sin(angle)
        draw.text((tx, ty), str(tick), font=_font(40), fill=MUTED, anchor="mm")
    shown = value * (0.15 + 0.85 * emphasis)
    angle = math.radians(180 + shown * 1.8)
    needle_len = radius - 40
    draw.line([(cx, cy),
               (cx + needle_len * math.cos(angle),
                cy + needle_len * math.sin(angle))],
              fill=INK, width=16)
    draw.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], fill=INK)
    zone_name = next(name for lo, hi, _c, name in _GAUGE_ZONES
                     if lo <= value < hi or (value == 100 and hi == 100))
    value_text = str(int(value)) if value == int(value) else f"{value:g}"
    draw.text((cx, cy + 130), value_text, font=_font(170, bold=True),
              fill=INK, anchor="mm")
    # 區間名放在儀表內側空白處，避免與大數字／字幕區重疊
    draw.text((cx, cy - 165), zone_name,
              font=_font(72, bold=True), fill=ACCENT, anchor="mm")


def _render_chart_image(spec: dict, emphasis: float = 1.0,
                        include_header: bool = True) -> Image.Image:
    img, draw = _canvas()
    # include_header=False：嵌入 presentation 外層 canvas 時用，
    # 標題/來源只畫一次，不與外層標題重複（2026-12-22 日報）。
    if include_header:
        _header(draw, str(spec.get("title_zh") or "數據圖表"),
                str(spec.get("source_note") or ""))
    series = list(spec.get("series") or [])
    chart_type = spec.get("chart_type")
    if chart_type == "index_gauge":
        _draw_gauge(draw, series, emphasis)
    elif chart_type == "price_change":
        _draw_price_change(draw, series, emphasis)
    else:  # bar_compare / amount_compare / 未知型別降級長條
        _draw_bars(draw, series, emphasis)
    return img


def render_chart(spec: dict, out_path) -> str:
    """繪製圖表 PNG（1920x1080），回傳輸出路徑字串。"""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    _render_chart_image(spec, emphasis=1.0).save(out)
    return str(out)


def render_bignum(spec: dict, out_path) -> str:
    """關鍵數字幕 PNG：標題＋巨大數字＋副標，字幕區保持乾淨。"""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    img, draw = _canvas()
    title = str(spec.get("title_zh") or "關鍵數字")
    display = str(spec.get("display") or spec.get("value") or "")
    sub = str(spec.get("sub_zh") or "")
    draw.rectangle([WIDTH // 2 - 60, 170, WIDTH // 2 + 60, 186], fill=ACCENT)
    title_font = _fit_font(draw, title, WIDTH - 320, 84)
    draw.text((WIDTH // 2, 270), title, font=title_font, fill=MUTED,
              anchor="mm")
    number_font = _fit_font(draw, display, WIDTH - 240, 300)
    draw.text((WIDTH // 2, 520), display, font=number_font, fill=INK,
              anchor="mm")
    if sub:
        draw.text((WIDTH // 2, 730), sub, font=_font(56), fill=TEAL,
                  anchor="mm")
    source_note = str(spec.get("source_note") or "")
    if source_note:
        draw.text((82, SUBTITLE_ZONE_TOP - 52), source_note,
                  font=_font(30), fill=MUTED)
    img.save(out)
    return str(out)


def render_chart_frames(spec: dict, out_dir, emphasis_at_sec: float = 0.0,
                        fps: int = 12, ramp_sec: float = 1.2) -> dict:
    """產出強調動畫幀序列（快速亮起，ramp <=2 秒）。

    幀：emphasis_at_sec 之前維持弱化狀態，之後 ramp_sec 內
    highlight 長條生長／儀表指針掃入／漲跌 chip 放大，尾幀為完整圖表。
    回傳 {frames:[path...], fps, emphasis_at_sec, ramp_sec}，並在
    out_dir 寫 frames.json。coordinator 以 ffmpeg -framerate fps
    -i frame_%03d.png 編碼，尾幀以 tpad clone 撐滿剩餘幕時長。
    """
    ramp_sec = min(max(ramp_sec, 0.1), 2.0)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    total_sec = max(0.0, emphasis_at_sec) + ramp_sec
    frame_count = max(2, int(round(total_sec * fps)) + 1)
    frames: list[str] = []
    for i in range(frame_count):
        t = i / fps
        if t <= emphasis_at_sec:
            progress = 0.0
        else:
            progress = min(1.0, (t - emphasis_at_sec) / ramp_sec)
            progress = progress * progress * (3 - 2 * progress)  # smoothstep  # ease-out
        frame_path = out / f"frame_{i:03d}.png"
        _render_chart_image(spec, emphasis=progress).save(frame_path)
        frames.append(str(frame_path))
    manifest = {"frames": frames, "fps": fps,
                "emphasis_at_sec": emphasis_at_sec, "ramp_sec": ramp_sec}
    (out / "frames.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
