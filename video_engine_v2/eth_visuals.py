"""Silky-smooth 30fps ETH deep-dive mixed-media visual generators for 【加密貨幣深入介紹 EP01】."""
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


def render_eth_chapter_divider_frame(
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
    accent = tuple(spec.get("accent", [135, 128, 255]))

    # Subtle glowing ETH diamond emblem on right
    cx, cy = 1560, 470
    s = int(170 * (0.85 + 0.15 * p))
    top_pts = [(cx, cy - s), (cx + int(s * 0.62), cy), (cx, cy + int(s * 0.28)), (cx - int(s * 0.62), cy)]
    bot_pts = [(cx, cy + int(s * 0.42)), (cx + int(s * 0.62), cy + int(s * 0.14)), (cx, cy + s), (cx - int(s * 0.62), cy + int(s * 0.14))]
    d.polygon(top_pts, fill=(*accent, int(75 * p)), outline=(*accent, int(210 * p)))
    d.polygon(bot_pts, fill=(96, 228, 255, int(55 * p)), outline=(96, 228, 255, int(190 * p)))

    # Main glass card on left-center
    x1, y1, x2, y2 = 120, 195, 1340, 775
    d.rounded_rectangle(
        [x1, y1, x2, y2], radius=28, fill=(16, 22, 42, 240), outline=(*accent, 220), width=3
    )

    f_pill = ImageFont.truetype(font_bold, 28)
    f_title = ImageFont.truetype(font_bold, 54)
    f_sub = ImageFont.truetype(font_reg, 30)
    f_prog = ImageFont.truetype(font_bold, 22)

    dx = int((1.0 - p) * 45)
    d.rounded_rectangle([x1 + 56 + dx, y1 + 52, x1 + 290 + dx, y1 + 108], radius=12, fill=(*accent, 245))
    d.text((x1 + 82 + dx, y1 + 63), ch_label, font=f_pill, fill=(14, 18, 32, 255))

    d.text((x1 + 56 + dx, y1 + 150), ch_title, font=f_title, fill=(255, 255, 255, 255))
    d.text((x1 + 56 + dx, y1 + 242), ch_sub, font=f_sub, fill=(195, 214, 242, 255))

    # Progress bar
    bar_x1, bar_y, bar_w = x1 + 56, y2 - 125, 1080
    d.rounded_rectangle([bar_x1, bar_y, bar_x1 + bar_w, bar_y + 18], radius=9, fill=(32, 44, 76, 255))
    fill_w = int(bar_w * (ch_num / max(1, ch_total)) * p)
    d.rounded_rectangle([bar_x1, bar_y, bar_x1 + max(18, fill_w), bar_y + 18], radius=9, fill=(*accent, 255))
    d.text((bar_x1, bar_y + 32), f"加密貨幣深入介紹 EP01｜章節進度 {ch_num} / {ch_total}", font=f_prog, fill=(180, 198, 225, 255))
    return im


def render_eth_quote_card_frame(
    t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]
) -> Image.Image:
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    p = ease_out_quart(min(1.0, t / 0.85))

    cx1, cy1, cx2, cy2 = 130, 155, 1790, 825
    accent = tuple(spec.get("accent", [135, 128, 255]))
    d.rounded_rectangle([cx1, cy1, cx2, cy2], radius=26, fill=(16, 23, 42, 242), outline=(*accent, 220), width=3)

    bar_h = int((cy2 - cy1 - 120) * p)
    d.rounded_rectangle([cx1 + 56, cy1 + 60, cx1 + 68, cy1 + 60 + bar_h], radius=6, fill=(*accent, 255))

    f_kicker = ImageFont.truetype(font_bold, 28)
    f_q = ImageFont.truetype(font_bold, 44)
    f_src = ImageFont.truetype(font_reg, 25)
    f_stat = ImageFont.truetype(font_bold, 66)
    f_stat_l = ImageFont.truetype(font_bold, 24)

    d.text((cx1 + 104, cy1 + 62), spec.get("quote_kicker", "核心觀點｜以太坊深度拆解"), font=f_kicker, fill=(255, 209, 102, 255))
    qlines = spec.get("quote_lines", ["「比特幣是數位黃金，", "以太坊是全球金融作業系統。」"])
    for i, txt in enumerate(qlines[:4]):
        lp = ease_out_cubic(max(0.0, min(1.0, (t - 0.2 - i * 0.5) / 0.5)))
        if lp <= 0.01:
            continue
        ly = cy1 + 150 + i * 94
        ldx = int((1.0 - lp) * 32)
        col = (255, 215, 110, int(255 * lp)) if i == len(qlines[:4]) - 1 else (255, 255, 255, int(255 * lp))
        d.text((cx1 + 104 + ldx, ly), txt, font=f_q, fill=col)

    d.text((cx1 + 104, cy2 - 84), spec.get("quote_source", "— 幣圈報報｜加密貨幣深入介紹 EP01"), font=f_src, fill=(175, 195, 225, 255))

    # Optional right-side highlight stat card
    stat_val = spec.get("stat_val", "")
    stat_lbl = spec.get("stat_lbl", "")
    if stat_val:
        sp = ease_out_quart(max(0.0, min(1.0, (t - 0.6) / 0.8)))
        sx1, sy1, sx2, sy2 = cx2 - 430, cy1 + 140, cx2 - 54, cy2 - 140
        d.rounded_rectangle([sx1, sy1, sx2, sy2], radius=20, fill=(24, 34, 66, int(240 * sp)), outline=(96, 228, 255, int(220 * sp)), width=2)
        d.text((sx1 + 32, sy1 + 42), stat_lbl, font=f_stat_l, fill=(175, 215, 245, int(255 * sp)))
        max_sw = (sx2 - sx1) - 56
        f_sv = f_stat
        for sz in (62, 52, 44, 38, 32):
            cand = ImageFont.truetype(font_bold, sz)
            if cand.getlength(stat_val) <= max_sw:
                f_sv = cand
                break
        d.text((sx1 + 28, sy1 + 122), stat_val, font=f_sv, fill=(96, 228, 255, int(255 * sp)))
    return im


def render_eth_cycle_chart_frame(
    t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]
) -> Image.Image:
    """Silky-smooth 30fps animated ETH 10-year price cycle & 2026/12 live KPI panel."""
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([60, 148, 1270, 865], radius=22, fill=(15, 22, 40, 240), outline=(116, 108, 255, 200), width=2)
    d.rounded_rectangle([1305, 148, 1860, 865], radius=22, fill=(18, 25, 45, 240), outline=(245, 166, 35, 200), width=2)

    f_ct = ImageFont.truetype(font_bold, 30)
    f_lbl = ImageFont.truetype(font_bold, 23)
    f_sm = ImageFont.truetype(font_reg, 21)
    f_big = ImageFont.truetype(font_bold, 60)

    d.text((96, 178), spec.get("chart_title", "以太幣 (ETH) 十年牛熊週期與 2026/12 現況"), font=f_ct, fill=(255, 255, 255, 255))
    ox, oy, ax_w, ax_h = 130, 775, 1060, 490
    d.line([(ox, oy), (ox + ax_w, oy)], fill=(120, 145, 190, 200), width=3)
    d.line([(ox, oy), (ox, oy - ax_h)], fill=(120, 145, 190, 200), width=3)

    # Key waypoints (u in 0..1, norm_y in 0..1 of $5,200 scale)
    waypoints = [
        (0.00, 0.02),
        (0.18, 0.28),  # 2018 ICO peak ~$1,400
        (0.28, 0.04),  # 2018 bear ~$85 (-94%)
        (0.52, 0.94),  # 2021 DeFi/NFT ~$4,891
        (0.64, 0.18),  # 2022 bear ~$880 (-82%)
        (0.84, 0.96),  # 2025/08 ATH $4,954
        (0.98, 0.31),  # 2026/12 $1,558.77 (-68.5%)
    ]
    curve_p = ease_out_cubic(min(1.0, t / 3.0))
    pts = []
    n_samples = 180
    max_i = max(2, int(n_samples * curve_p))
    for i in range(max_i + 1):
        u = i / n_samples
        # Piecewise smoothstep interpolation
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
        d.line(pts, fill=(135, 128, 255, 255), width=6)

    callouts = [
        (0.18, 0.28, "2018 $1,400", (255, 180, 120), 0.5),
        (0.52, 0.94, "2021 $4,891", (96, 228, 255), 1.4),
        (0.84, 0.96, "2025/08 ATH $4,954", (255, 209, 102), 2.2),
        (0.98, 0.31, "2026/12 $1,559 (-68.5%)", (255, 110, 110), 2.8),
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
        bx = max(ox + 10, min(ox + ax_w - bw - 10, mx - bw // 2))
        by = max(225, my - 62) if yv < 0.85 else my + 20
        d.rounded_rectangle([bx, by, bx + bw, by + 40], radius=10, fill=(22, 32, 58, int(235 * mp)), outline=(*col, int(230 * mp)), width=2)
        d.text((bx + 13, by + 6), label, font=f_lbl, fill=(255, 255, 255, int(255 * mp)))

    # Right KPI panel
    d.rounded_rectangle([1335, 178, 1830, 226], radius=10, fill=(91, 82, 229, 240))
    d.text((1378, 188), "2026年12月 核實鏈上數據", font=f_lbl, fill=(255, 255, 255, 255))

    k1p = ease_out_quart(max(0.0, min(1.0, (t - 1.0) / 1.2)))
    val1 = int(1907 * k1p)
    d.rounded_rectangle([1335, 260, 1830, 515], radius=16, fill=(26, 36, 66, 230), outline=(96, 228, 255, 180), width=2)
    d.text((1365, 286), "ETH 總市值（全球第二大）", font=f_lbl, fill=(170, 215, 245, 255))
    d.text((1365, 342), f"${val1:,}億", font=f_big, fill=(96, 228, 255, 255))
    d.text((1365, 434), "自歷史高點回撤 -68.5%・恐慌指數 12", font=f_sm, fill=(205, 220, 240, 255))

    k2p = ease_out_quart(max(0.0, min(1.0, (t - 2.0) / 1.2)))
    val2 = round(54.4 * k2p, 1)
    d.rounded_rectangle([1335, 548, 1830, 825], radius=16, fill=(26, 36, 66, 230), outline=(255, 209, 102, 190), width=2)
    d.text((1365, 574), "全球 DeFi 鎖倉市佔率 (L1)", font=f_lbl, fill=(255, 220, 145, 255))
    d.text((1365, 630), f"{val2:.1f}%", font=f_big, fill=(255, 209, 102, 255))
    d.text((1365, 722), "TVL $331.3億・穩定幣 $1,293億遙遙領先", font=f_sm, fill=(205, 220, 240, 255))
    return im


def render_eth_timeline_frame(
    t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]
) -> Image.Image:
    """Silky-smooth 30fps horizontal animated milestone timeline."""
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([80, 152, 1840, 855], radius=24, fill=(15, 22, 42, 242), outline=(96, 228, 255, 195), width=2)

    f_ct = ImageFont.truetype(font_bold, 34)
    f_yr = ImageFont.truetype(font_bold, 28)
    f_mt = ImageFont.truetype(font_bold, 24)
    f_md = ImageFont.truetype(font_reg, 21)

    d.text((126, 184), spec.get("chart_title", "以太坊關鍵演進時間軸"), font=f_ct, fill=(255, 255, 255, 255))

    milestones = spec.get("milestones", [
        ("2013", "白皮書發布", "19歲 Vitalik 提出世界電腦"),
        ("2016", "The DAO 分叉", "ETH 與 ETC 正式分家"),
        ("2020", "DeFi Summer", "Uniswap・Aave 引爆鏈上金融"),
        ("2022", "The Merge", "轉型 PoS・耗電大降 99.95%"),
        ("2024", "Dencun Blobs", "L2 手續費暴降 90%+"),
        ("2026–27", "Pectra / Glamsterdam", "ePBS 與擴容新階段"),
    ])

    n = min(6, len(milestones))
    x_start, x_end, line_y = 170, 1750, 515
    lp = ease_out_cubic(min(1.0, t / 2.2))
    d.line([(x_start, line_y), (x_end, line_y)], fill=(45, 62, 98, 255), width=6)
    d.line([(x_start, line_y), (x_start + int((x_end - x_start) * lp), line_y)], fill=(96, 228, 255, 255), width=6)

    palette = [(135, 128, 255), (255, 130, 130), (96, 228, 255), (86, 214, 155), (255, 209, 102), (185, 145, 255)]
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
        d.rounded_rectangle([cx1, cy1, cx1 + card_w, cy1 + card_h], radius=16, fill=(22, 32, 60, int(238 * mp)), outline=(*col, int(220 * mp)), width=2)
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
    "render_eth_chapter_divider_frame",
    "render_eth_quote_card_frame",
    "render_eth_cycle_chart_frame",
    "render_eth_timeline_frame",
    "render_comparison_chart_frame",
    "render_bars_chart_frame",
    "render_allocation_chart_frame",
    "render_checklist_chart_frame",
    "render_broll_kenburns_frame",
]
