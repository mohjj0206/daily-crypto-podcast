"""Silky-smooth 30fps Solana deep-dive mixed-media visual generators for 【加密貨幣深入介紹 EP02】."""
from __future__ import annotations

import math
from typing import Any
from PIL import Image, ImageDraw, ImageFont

from video_engine_v2.book_visuals import (
    _dark_studio_bg,
    ease_out_cubic,
    ease_out_quart,
    render_allocation_chart_frame,
    render_bars_chart_frame,
    render_broll_kenburns_frame,
    render_comparison_chart_frame,
    render_checklist_chart_frame,
)

W, H = 1920, 1080
SOL_PURPLE = (153, 69, 255)
SOL_MINT = (20, 241, 149)
SOL_CYAN = (0, 194, 255)


def _draw_solana_emblem(d: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, alpha_mult: float) -> None:
    """Draw stylized 3-bar Solana parallelogram emblem."""
    bar_w = int(210 * scale)
    bar_h = int(42 * scale)
    skew = int(34 * scale)
    gap = int(66 * scale)
    colors = [SOL_MINT, SOL_CYAN, SOL_PURPLE]
    dirs = [1, -1, 1]
    for i, (col, dr) in enumerate(zip(colors, dirs)):
        y0 = cy - gap + i * gap - bar_h // 2
        y1 = y0 + bar_h
        x0 = cx - bar_w // 2
        x1 = cx + bar_w // 2
        if dr > 0:
            pts = [(x0 + skew, y0), (x1 + skew, y0), (x1 - skew, y1), (x0 - skew, y1)]
        else:
            pts = [(x0 - skew, y0), (x1 - skew, y0), (x1 + skew, y1), (x0 + skew, y1)]
        d.polygon(pts, fill=(*col, int(95 * alpha_mult)), outline=(*col, int(230 * alpha_mult)))


def render_sol_chapter_divider_frame(
    t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]
) -> Image.Image:
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    p = ease_out_quart(min(1.0, t / 0.85))

    ch_num = int(spec.get("ch_num", 1))
    ch_total = int(spec.get("ch_total", 8))
    ch_label = spec.get("ch_label", f"PART {ch_num:02d}")
    ch_title = spec.get("ch_title", "")
    ch_sub = spec.get("ch_sub", "")
    accent = tuple(spec.get("accent", list(SOL_MINT)))

    _draw_solana_emblem(d, 1590, 480, 0.88 + 0.14 * p, p)

    x1, y1, x2, y2 = 115, 190, 1360, 780
    d.rounded_rectangle(
        [x1, y1, x2, y2], radius=28, fill=(14, 18, 36, 242), outline=(*accent, 220), width=3
    )

    f_pill = ImageFont.truetype(font_bold, 28)
    f_title = ImageFont.truetype(font_bold, 52)
    f_sub = ImageFont.truetype(font_reg, 29)
    f_prog = ImageFont.truetype(font_bold, 22)

    dx = int((1.0 - p) * 45)
    d.rounded_rectangle([x1 + 56 + dx, y1 + 52, x1 + 295 + dx, y1 + 108], radius=12, fill=(*accent, 245))
    d.text((x1 + 82 + dx, y1 + 63), ch_label, font=f_pill, fill=(12, 16, 28, 255))

    # Fit title cleanly
    for sz in (52, 46, 42):
        cand = ImageFont.truetype(font_bold, sz)
        if cand.getlength(ch_title) <= (x2 - x1 - 112):
            f_title = cand
            break
    d.text((x1 + 56 + dx, y1 + 150), ch_title, font=f_title, fill=(255, 255, 255, 255))
    d.text((x1 + 56 + dx, y1 + 242), ch_sub, font=f_sub, fill=(195, 220, 242, 255))

    bar_x1, bar_y, bar_w = x1 + 56, y2 - 125, 1110
    d.rounded_rectangle([bar_x1, bar_y, bar_x1 + bar_w, bar_y + 18], radius=9, fill=(30, 42, 74, 255))
    fill_w = int(bar_w * (ch_num / max(1, ch_total)) * p)
    d.rounded_rectangle([bar_x1, bar_y, bar_x1 + max(18, fill_w), bar_y + 18], radius=9, fill=(*accent, 255))
    d.text((bar_x1, bar_y + 32), f"加密貨幣深入介紹 EP02｜Solana 章節進度 {ch_num} / {ch_total}", font=f_prog, fill=(185, 206, 232, 255))
    return im


def render_sol_quote_card_frame(
    t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]
) -> Image.Image:
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    p = ease_out_quart(min(1.0, t / 0.85))

    cx1, cy1, cx2, cy2 = 130, 155, 1790, 825
    accent = tuple(spec.get("accent", list(SOL_PURPLE)))
    d.rounded_rectangle([cx1, cy1, cx2, cy2], radius=26, fill=(15, 20, 38, 244), outline=(*accent, 225), width=3)

    bar_h = int((cy2 - cy1 - 120) * p)
    d.rounded_rectangle([cx1 + 56, cy1 + 60, cx1 + 68, cy1 + 60 + bar_h], radius=6, fill=(*accent, 255))

    f_kicker = ImageFont.truetype(font_bold, 28)
    f_q = ImageFont.truetype(font_bold, 44)
    f_src = ImageFont.truetype(font_reg, 28)

    d.text((cx1 + 104, cy1 + 74), spec.get("kicker", "核心洞察"), font=f_kicker, fill=(*accent, 255))
    quote_lines = spec.get("quote_lines", [])
    y = cy1 + 168
    for idx, ln in enumerate(quote_lines):
        lp = ease_out_cubic(max(0.0, min(1.0, (t - 0.25 - idx * 0.35) / 0.55)))
        if lp <= 0.01:
            continue
        dy = int((1.0 - lp) * 20)
        d.text((cx1 + 104, y + dy), ln, font=f_q, fill=(255, 255, 255, int(255 * lp)))
        y += 80

    src = spec.get("source", "")
    if src:
        sp = ease_out_cubic(max(0.0, min(1.0, (t - 1.1) / 0.5)))
        d.text((cx1 + 104, cy2 - 92), src, font=f_src, fill=(176, 198, 228, int(255 * sp)))
    return im


def render_sol_cycle_chart_frame(
    t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]
) -> Image.Image:
    """Silky-smooth 30fps SOL price roller coaster (2020->2026) + Dec 2026 KPI panel."""
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)

    d.rounded_rectangle([70, 145, 1275, 865], radius=24, fill=(15, 20, 40, 242), outline=(*SOL_PURPLE, 200), width=2)
    d.rounded_rectangle([1305, 145, 1855, 865], radius=24, fill=(15, 20, 40, 242), outline=(*SOL_MINT, 200), width=2)

    f_ct = ImageFont.truetype(font_bold, 32)
    f_lbl = ImageFont.truetype(font_bold, 22)
    f_big = ImageFont.truetype(font_bold, 54)
    f_sm = ImageFont.truetype(font_reg, 21)

    d.text((108, 174), spec.get("chart_title", "SOL 歷史價格雲霄飛車（2020–2026/12）"), font=f_ct, fill=(255, 255, 255, 255))

    ox, oy, ax_w, ax_h = 130, 775, 1085, 510
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        gy = oy - int(ax_h * frac)
        d.line([(ox, gy), (ox + ax_w, gy)], fill=(38, 50, 82, 160), width=1)

    # Normalized waypoints: 2020 $0.50 -> 2021/11 $260 -> 2022/12 FTX $8 -> 2025/01 ATH $295.40 -> 2026/12 $60
    waypoints = [
        (0.00, 0.02),
        (0.18, 0.14),
        (0.32, 0.86),  # 2021/11 $260
        (0.47, 0.04),  # 2022/12 FTX $8 (-97%)
        (0.62, 0.34),  # 2023/12 $100
        (0.79, 0.98),  # 2025/01 ATH $295.40
        (0.90, 0.52),  # late 2025 ETF launch
        (0.98, 0.21),  # 2026/12 ~$60 (-80%)
    ]
    curve_p = ease_out_cubic(min(1.0, t / 3.0))
    pts = []
    n_samples = 200
    max_i = max(2, int(n_samples * curve_p))
    for i in range(max_i + 1):
        u = i / n_samples
        for k in range(len(waypoints) - 1):
            u0, y0 = waypoints[k]
            u1, y1 = waypoints[k + 1]
            if u0 <= u <= u1 or k == len(waypoints) - 2:
                s = max(0.0, min(1.0, (u - u0) / max(1e-6, u1 - u0)))
                ss = s * s * (3.0 - 2.0 * s)
                yv = y0 + (y1 - y0) * ss
                pts.append((ox + int(u * ax_w), oy - int(yv * ax_h)))
                break
    if len(pts) >= 2:
        d.line(pts, fill=(*SOL_MINT, 255), width=6)

    callouts = [
        (0.32, 0.86, "2021/11 $260", SOL_CYAN, 0.6),
        (0.47, 0.04, "2022/12 FTX $8 (-97%)", (255, 105, 105), 1.3),
        (0.79, 0.98, "2025/01 ATH $295.40", (255, 209, 102), 2.1),
        (0.98, 0.21, "2026/12 $60 (-80%)", (255, 120, 145), 2.8),
    ]
    for u, yv, label, col, delay in callouts:
        mp = ease_out_quart(max(0.0, min(1.0, (t - delay) / 0.5)))
        if mp <= 0.02:
            continue
        mx = ox + int(u * ax_w)
        my = oy - int(yv * ax_h)
        r = int(11 * mp)
        d.ellipse([mx - r, my - r, mx + r, my + r], fill=(*col, 255), outline=(255, 255, 255, 255), width=2)
        bw = int(f_lbl.getlength(label)) + 26
        bx = max(ox + 8, min(ox + ax_w - bw - 8, mx - bw // 2))
        by = max(230, my - 58) if yv < 0.82 else my + 20
        d.rounded_rectangle([bx, by, bx + bw, by + 40], radius=10, fill=(22, 30, 56, int(238 * mp)), outline=(*col, int(230 * mp)), width=2)
        d.text((bx + 13, by + 6), label, font=f_lbl, fill=(255, 255, 255, int(255 * mp)))

    d.rounded_rectangle([1335, 178, 1825, 226], radius=10, fill=(*SOL_PURPLE, 240))
    d.text((1378, 188), "2026年12月 核實市場數據", font=f_lbl, fill=(255, 255, 255, 255))

    k1p = ease_out_quart(max(0.0, min(1.0, (t - 0.9) / 1.1)))
    val1 = round(358.6 * k1p, 1)
    d.rounded_rectangle([1335, 258, 1825, 515], radius=16, fill=(24, 34, 62, 232), outline=(*SOL_CYAN, 185), width=2)
    d.text((1365, 284), "SOL 總市值（約 $60 / 枚）", font=f_lbl, fill=(170, 225, 248, 255))
    d.text((1365, 342), f"${val1:.1f}億", font=f_big, fill=(*SOL_CYAN, 255))
    d.text((1365, 434), "距 ATH 回撤 -80%・恐慌指數 11–13", font=f_sm, fill=(205, 220, 240, 255))

    k2p = ease_out_quart(max(0.0, min(1.0, (t - 1.8) / 1.1)))
    val2 = round(13.9 * k2p, 2)
    d.rounded_rectangle([1335, 548, 1825, 825], radius=16, fill=(24, 34, 62, 232), outline=(*SOL_MINT, 195), width=2)
    d.text((1365, 574), "美國現貨 SOL ETF 累計淨流入", font=f_lbl, fill=(165, 245, 210, 255))
    d.text((1365, 630), f"+${val2:.2f}億", font=f_big, fill=(*SOL_MINT, 255))
    d.text((1365, 722), "2026熊市全年仍淨流入 +$6.24億美元", font=f_sm, fill=(205, 220, 240, 255))
    return im


def render_sol_etf_flows_frame(
    t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]
) -> Image.Image:
    """Silky-smooth 30fps 2026 monthly US Spot Solana ETF net flows bar chart."""
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([80, 148, 1840, 860], radius=24, fill=(15, 20, 40, 244), outline=(*SOL_MINT, 195), width=2)

    f_ct = ImageFont.truetype(font_bold, 34)
    f_sub = ImageFont.truetype(font_reg, 23)
    f_val = ImageFont.truetype(font_bold, 20)
    f_m = ImageFont.truetype(font_bold, 22)

    d.text((126, 178), spec.get("chart_title", "2026年 美國現貨 Solana ETF 逐月淨流入（億美元／百萬美元）"), font=f_ct, fill=(255, 255, 255, 255))
    d.text((126, 226), spec.get("chart_subtitle", "熊市裡全年淨流入 +$6.24億・累計總淨流入 $13.9億（截至 2026/12/18）"), font=f_sub, fill=(175, 235, 212, 255))

    months = [
        ("1月", 104.7), ("2月", 63.0), ("3月", 45.4), ("4月", 38.7),
        ("5月", 115.3), ("6月", -0.8), ("7月", 14.6), ("8月", 193.5),
        ("9月", 265.0), ("10月", -139.5), ("11月", -63.2), ("12月", -12.6),
    ]
    zero_y = 615
    x_start = 155
    step = 135
    bar_w = 84
    scale_pos = 310.0 / 270.0
    scale_neg = 115.0 / 145.0

    d.line([(125, zero_y), (1795, zero_y)], fill=(120, 145, 185, 220), width=2)
    for idx, (m_lbl, val) in enumerate(months):
        bp = ease_out_quart(max(0.0, min(1.0, (t - 0.15 - idx * 0.14) / 0.55)))
        cx = x_start + idx * step
        x1, x2 = cx, cx + bar_w
        if val >= 0:
            h = max(3, int(val * scale_pos * bp))
            y1, y2 = zero_y - h, zero_y
            col = SOL_MINT if val >= 100 else SOL_CYAN
            d.rounded_rectangle([x1, y1, x2, y2], radius=8, fill=(*col, 235))
            if bp > 0.3:
                txt = f"+{val:.0f}M"
                tw = int(f_val.getlength(txt))
                d.text((cx + (bar_w - tw) // 2, y1 - 30), txt, font=f_val, fill=(*col, int(255 * bp)))
        else:
            h = max(3, int(abs(val) * scale_neg * bp))
            y1, y2 = zero_y, zero_y + h
            col = (255, 105, 115)
            d.rounded_rectangle([x1, y1, x2, y2], radius=8, fill=(*col, 235))
            if bp > 0.3:
                txt = f"{val:.0f}M"
                tw = int(f_val.getlength(txt))
                d.text((cx + (bar_w - tw) // 2, y2 + 8), txt, font=f_val, fill=(*col, int(255 * bp)))
        tw_m = int(f_m.getlength(m_lbl))
        d.text((cx + (bar_w - tw_m) // 2, zero_y + 178), m_lbl, font=f_m, fill=(210, 224, 245, 255))
    return im


def render_sol_timeline_frame(
    t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]
) -> Image.Image:
    """Silky-smooth 30fps horizontal animated Solana milestone timeline."""
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([80, 152, 1840, 855], radius=24, fill=(15, 20, 40, 242), outline=(*SOL_CYAN, 195), width=2)

    f_ct = ImageFont.truetype(font_bold, 34)
    f_yr = ImageFont.truetype(font_bold, 28)
    f_mt = ImageFont.truetype(font_bold, 24)
    f_md = ImageFont.truetype(font_reg, 21)

    d.text((126, 184), spec.get("chart_title", "Solana 2017–2026 關鍵演進時間軸"), font=f_ct, fill=(255, 255, 255, 255))

    milestones = spec.get("milestones", [
        ("2017", "白皮書發布", "前高通工程師提出 PoH"),
        ("2020", "主網上線", "主打高吞吐與低手續費"),
        ("2022/12", "FTX 崩盤 $8", "暴跌 97%・市場宣告死亡"),
        ("2024–25", "鏈上大爆發", "迷因/DEX創高・ATH $295"),
        ("2025/10", "美國現貨ETF", "累計淨流入突破 $13.9億"),
        ("2026/10", "Alpenglow上線", "150ms 終局性・新共識時代"),
    ])

    n = min(6, len(milestones))
    x_start, x_end, line_y = 170, 1750, 515
    lp = ease_out_cubic(min(1.0, t / 2.2))
    d.line([(x_start, line_y), (x_end, line_y)], fill=(45, 60, 96, 255), width=6)
    d.line([(x_start, line_y), (x_start + int((x_end - x_start) * lp), line_y)], fill=(*SOL_MINT, 255), width=6)

    palette = [SOL_PURPLE, SOL_CYAN, (255, 110, 110), (255, 209, 102), SOL_MINT, (185, 145, 255)]
    for i, (yr, title, desc) in enumerate(milestones[:n]):
        mp = ease_out_quart(max(0.0, min(1.0, (t - 0.25 - i * 0.35) / 0.55)))
        if mp <= 0.02:
            continue
        mx = x_start + int((x_end - x_start) * (i / max(1, n - 1)))
        col = palette[i % len(palette)]
        r = int(16 * mp)
        d.ellipse([mx - r, line_y - r, mx + r, line_y + r], fill=(*col, 255), outline=(255, 255, 255, 255), width=3)

        above = (i % 2 == 0)
        card_w, card_h = 300, 178
        cx1 = max(105, min(1815 - card_w, mx - card_w // 2))
        cy1 = (line_y - 44 - card_h - int((1.0 - mp) * 20)) if above else (line_y + 44 + int((1.0 - mp) * 20))
        a = int(255 * mp)
        d.rounded_rectangle([cx1, cy1, cx1 + card_w, cy1 + card_h], radius=16, fill=(22, 30, 58, int(238 * mp)), outline=(*col, int(220 * mp)), width=2)
        d.text((cx1 + 18, cy1 + 16), yr, font=f_yr, fill=(*col, a))
        f_tfit = f_mt
        for sz in (24, 21, 19):
            cand = ImageFont.truetype(font_bold, sz)
            if cand.getlength(title) <= card_w - 36:
                f_tfit = cand
                break
        d.text((cx1 + 18, cy1 + 58), title, font=f_tfit, fill=(255, 255, 255, a))
        if f_md.getlength(desc) <= card_w - 36:
            d.text((cx1 + 18, cy1 + 104), desc, font=f_md, fill=(195, 212, 238, a))
        elif "・" in desc:
            p1, p2 = desc.split("・", 1)
            d.text((cx1 + 18, cy1 + 98), p1, font=f_md, fill=(195, 212, 238, a))
            d.text((cx1 + 18, cy1 + 130), p2, font=f_md, fill=(195, 212, 238, a))
        else:
            mid = len(desc) // 2
            d.text((cx1 + 18, cy1 + 98), desc[:mid], font=f_md, fill=(195, 212, 238, a))
            d.text((cx1 + 18, cy1 + 130), desc[mid:], font=f_md, fill=(195, 212, 238, a))
    return im


__all__ = [
    "render_sol_chapter_divider_frame",
    "render_sol_quote_card_frame",
    "render_sol_cycle_chart_frame",
    "render_sol_etf_flows_frame",
    "render_sol_timeline_frame",
    "render_comparison_chart_frame",
    "render_bars_chart_frame",
    "render_allocation_chart_frame",
    "render_checklist_chart_frame",
    "render_broll_kenburns_frame",
]
