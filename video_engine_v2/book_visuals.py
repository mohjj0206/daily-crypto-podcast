"""Silky-smooth 30fps book-specific mixed-media visual generators for 好書深潛 EP03 (Full 35-min Edition)."""
from __future__ import annotations

import math
from typing import Any
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1920, 1080
_BG_CACHE: Image.Image | None = None


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_quart(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 4


def _dark_studio_bg() -> Image.Image:
    global _BG_CACHE
    if _BG_CACHE is None:
        im = Image.new("RGBA", (W, H), (10, 14, 26, 255))
        d = ImageDraw.Draw(im)
        for x in range(0, W, 96):
            d.line([(x, 0), (x, H)], fill=(25, 36, 62, 68), width=1)
        for y in range(0, H, 96):
            d.line([(0, y), (W, y)], fill=(25, 36, 62, 68), width=1)
        _BG_CACHE = im
    return _BG_CACHE.copy()


def render_book_cover_frame(t: float, dur: float, cover_img: Image.Image, font_bold: str, font_reg: str, spec: dict[str, Any]) -> Image.Image:
    im = _dark_studio_bg()
    p = ease_out_quart(min(1.0, t / 1.0))

    cov_h = 660
    cov_w = int(cover_img.width * cov_h / cover_img.height)
    cov = cover_img.resize((cov_w, cov_h), Image.Resampling.LANCZOS).convert("RGBA")
    cx = int(175 - (1.0 - p) * 55)
    cy = int(155 + math.sin(t * 1.4) * 5)
    im.paste(cov, (cx, cy), cov)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([cx, cy, cx + cov_w, cy + cov_h], radius=6, outline=(255, 215, 120, 220), width=3)

    rx = 740
    f_tag = ImageFont.truetype(font_bold, 24)
    f_title = ImageFont.truetype(font_bold, 60)
    f_sub = ImageFont.truetype(font_bold, 36)
    f_meta = ImageFont.truetype(font_reg, 25)
    f_pill = ImageFont.truetype(font_bold, 24)

    tag_txt = spec.get("tag", "好書深潛 EP03｜35 分鐘完整深度解析")
    d.rounded_rectangle([rx, 138, rx + 470, 186], radius=10, fill=(245, 166, 35, 240))
    d.text((rx + 20, 147), tag_txt, font=f_tag, fill=(18, 20, 32, 255))

    dx = int((1.0 - p) * 40)
    d.text((rx + dx, 204), "《下一輪財富浪潮》", font=f_title, fill=(255, 255, 255, 255))
    d.text((rx + dx + 6, 280), "加密貨幣投資全解析", font=f_sub, fill=(255, 209, 102, 255))
    d.text((rx + dx + 6, 336), "作者：Zac W、Dave C ｜ 經緯文化 ｜ 全書 9 大章節・208 頁", font=f_meta, fill=(195, 210, 235, 255))

    bullets = spec.get("bullets", [
        ("CH 1–2", "華爾街現貨 ETF 典範轉移 × Stripe / PayPal 穩定幣支付"),
        ("CH 3–4", "台灣金管會 VASP 合規現場 × 台幣安全出入金實戰"),
        ("CH 5–6", "Web3 錢包私鑰掌控 × CEX / DeFi / CeDeFi 工具箱"),
        ("CH 7–9", "RWA・AI・DePIN 賽道研究法 × 反脆弱配置 × 2026 時事對照"),
    ])
    for idx, (ch_tag, desc) in enumerate(bullets[:4]):
        bp = ease_out_cubic(max(0.0, min(1.0, (t - 0.35 - idx * 0.35) / 0.5)))
        if bp <= 0.01:
            continue
        by = 415 + idx * 96
        bdx = int((1.0 - bp) * 45)
        alpha = int(255 * bp)
        d.rounded_rectangle([rx + bdx, by, 1840 + bdx, by + 76], radius=14, fill=(20, 29, 52, int(230 * bp)), outline=(91, 82, 229, int(200 * bp)), width=2)
        d.rounded_rectangle([rx + bdx + 16, by + 15, rx + bdx + 140, by + 61], radius=9, fill=(91, 82, 229, alpha))
        d.text((rx + bdx + 28, by + 22), ch_tag, font=f_pill, fill=(255, 255, 255, alpha))
        d.text((rx + bdx + 160, by + 22), desc, font=f_pill, fill=(240, 245, 255, alpha))
    return im


def render_chapter_divider_frame(t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]) -> Image.Image:
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    p = ease_out_quart(min(1.0, t / 0.85))

    ch_num = int(spec.get("ch_num", 1))
    ch_total = int(spec.get("ch_total", 9))
    ch_label = spec.get("ch_label", f"PART {ch_num:02d}")
    ch_title = spec.get("ch_title", "")
    ch_sub = spec.get("ch_sub", "")
    is_2026 = "2026" in ch_label or "2026" in ch_title
    accent = (230, 82, 60) if is_2026 else (245, 180, 60)

    # Central dramatic editorial divider panel
    cx1, cy1, cx2, cy2 = 160, 210, 1760, 770
    d.rounded_rectangle([cx1, cy1, cx2, cy2], radius=28, fill=(16, 23, 44, 242), outline=(*accent, 230), width=3)

    f_num = ImageFont.truetype(font_bold, 130)
    f_lbl = ImageFont.truetype(font_bold, 32)
    f_title = ImageFont.truetype(font_bold, 62)
    f_sub = ImageFont.truetype(font_reg, 32)

    # Giant ghost chapter number
    d.text((cx2 - 260, cy1 + 40), f"{ch_num:02d}", font=f_num, fill=(*accent, 55))

    dx = int((1.0 - p) * 50)
    d.rounded_rectangle([cx1 + 70 + dx, cy1 + 68, cx1 + 410 + dx, cy1 + 124], radius=12, fill=(*accent, 240))
    d.text((cx1 + 92 + dx, cy1 + 78), ch_label, font=f_lbl, fill=(16, 18, 28, 255) if not is_2026 else (255, 255, 255, 255))

    d.text((cx1 + 70 + dx, cy1 + 172), ch_title, font=f_title, fill=(255, 255, 255, int(255 * p)))
    d.text((cx1 + 72 + dx, cy1 + 274), ch_sub, font=f_sub, fill=(195, 212, 238, int(255 * p)))

    # Smooth 9-chapter progress bar
    bar_x1, bar_x2, bar_y = cx1 + 70, cx2 - 70, cy2 - 96
    bar_w = bar_x2 - bar_x1
    d.rounded_rectangle([bar_x1, bar_y, bar_x2, bar_y + 18], radius=9, fill=(36, 48, 82, 255))
    fill_w = int(bar_w * (ch_num / max(1, ch_total)) * p)
    d.rounded_rectangle([bar_x1, bar_y, bar_x1 + max(18, fill_w), bar_y + 18], radius=9, fill=(*accent, 255))
    d.text((bar_x1, bar_y + 30), f"全書深潛進度：{ch_num} / {ch_total}", font=ImageFont.truetype(font_bold, 22), fill=(180, 198, 225, 255))

    return im


def render_quote_card_frame(t: float, dur: float, cover_img: Image.Image, font_bold: str, font_reg: str, spec: dict[str, Any]) -> Image.Image:
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    p = ease_out_quart(min(1.0, t / 0.85))
    cx1, cy1, cx2, cy2 = 160, 155, 1760, 820
    d.rounded_rectangle([cx1, cy1, cx2, cy2], radius=26, fill=(16, 23, 42, 242), outline=(245, 180, 60, 220), width=3)
    bar_h = int((cy2 - cy1 - 120) * p)
    d.rounded_rectangle([cx1 + 56, cy1 + 60, cx1 + 68, cy1 + 60 + bar_h], radius=6, fill=(255, 209, 102, 255))

    f_kicker = ImageFont.truetype(font_bold, 28)
    f_q = ImageFont.truetype(font_bold, 44)
    f_src = ImageFont.truetype(font_reg, 25)

    d.text((cx1 + 104, cy1 + 62), spec.get("quote_kicker", "原書核心金句｜《下一輪財富浪潮》"), font=f_kicker, fill=(255, 209, 102, 255))
    qlines = spec.get("quote_lines", ["「每一次財富重分配，", "都伴隨技術與金融規則的改變。」"])
    for i, txt in enumerate(qlines[:4]):
        lp = ease_out_cubic(max(0.0, min(1.0, (t - 0.2 - i * 0.55) / 0.5)))
        if lp <= 0.01:
            continue
        ly = cy1 + 150 + i * 96
        ldx = int((1.0 - lp) * 32)
        col = (255, 215, 110, int(255 * lp)) if i == len(qlines[:4]) - 1 else (255, 255, 255, int(255 * lp))
        d.text((cx1 + 104 + ldx, ly), txt, font=f_q, fill=col)

    d.text((cx1 + 104, cy2 - 84), spec.get("quote_source", "— Zac W、Dave C《下一輪財富浪潮：加密貨幣投資全解析》"), font=f_src, fill=(175, 195, 225, 255))

    cov_h = 320
    cov_w = int(cover_img.width * cov_h / cover_img.height)
    cov = cover_img.resize((cov_w, cov_h), Image.Resampling.LANCZOS).convert("RGBA")
    im.paste(cov, (cx2 - cov_w - 60, cy1 + 165), cov)
    return im


def render_comparison_chart_frame(t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]) -> Image.Image:
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    f_ht = ImageFont.truetype(font_bold, 34)
    f_row_k = ImageFont.truetype(font_bold, 25)
    f_row_v = ImageFont.truetype(font_reg, 25)

    left_title = spec.get("left_title", "過去舊模式")
    right_title = spec.get("right_title", "新一代結構")
    rows = spec.get("rows", [])

    # Two side-by-side panels
    d.rounded_rectangle([80, 156, 920, 845], radius=22, fill=(22, 24, 44, 240), outline=(230, 100, 100, 195), width=2)
    d.rounded_rectangle([1000, 156, 1840, 845], radius=22, fill=(16, 28, 48, 240), outline=(96, 228, 255, 210), width=2)

    d.rounded_rectangle([110, 184, 890, 248], radius=12, fill=(190, 62, 62, 220))
    d.text((138, 195), left_title, font=f_ht, fill=(255, 255, 255, 255))

    d.rounded_rectangle([1030, 184, 1810, 248], radius=12, fill=(40, 145, 195, 230))
    d.text((1058, 195), right_title, font=f_ht, fill=(255, 255, 255, 255))

    for i, row in enumerate(rows[:4]):
        rp = ease_out_cubic(max(0.0, min(1.0, (t - 0.35 - i * 0.55) / 0.5)))
        if rp <= 0.01:
            continue
        ry = 282 + i * 134
        dx = int((1.0 - rp) * 35)
        a = int(255 * rp)
        lbl, lv, rv = row[0], row[1], row[2]
        d.rounded_rectangle([110 - dx, ry, 890 - dx, ry + 112], radius=14, fill=(32, 34, 58, int(230 * rp)))
        d.text((136 - dx, ry + 16), lbl, font=f_row_k, fill=(255, 175, 165, a))
        d.text((136 - dx, ry + 56), lv, font=f_row_v, fill=(240, 242, 250, a))

        d.rounded_rectangle([1030 + dx, ry, 1810 + dx, ry + 112], radius=14, fill=(24, 42, 70, int(230 * rp)))
        d.text((1056 + dx, ry + 16), lbl, font=f_row_k, fill=(130, 235, 255, a))
        d.text((1056 + dx, ry + 56), rv, font=f_row_v, fill=(255, 255, 255, a))

    return im


def render_bars_chart_frame(t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]) -> Image.Image:
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([90, 152, 1830, 855], radius=24, fill=(15, 22, 42, 240), outline=(80, 110, 175, 190), width=2)

    f_ct = ImageFont.truetype(font_bold, 34)
    f_lbl = ImageFont.truetype(font_bold, 26)
    f_val = ImageFont.truetype(font_bold, 28)
    f_sub = ImageFont.truetype(font_reg, 22)

    d.text((136, 184), spec.get("chart_title", "核心數據對比"), font=f_ct, fill=(255, 255, 255, 255))
    bars = spec.get("bars", [])
    palette = [(96, 228, 255), (255, 209, 102), (145, 130, 255), (86, 214, 155), (255, 130, 130)]

    max_w = 1080
    for i, item in enumerate(bars[:5]):
        bp = ease_out_quart(max(0.0, min(1.0, (t - 0.3 - i * 0.4) / 0.85)))
        by = 265 + i * 112
        lbl, pct, val_txt, note = item[0], float(item[1]), item[2], item[3]
        col = palette[i % len(palette)]
        d.text((136, by), lbl, font=f_lbl, fill=(240, 245, 255, 255))
        d.text((136, by + 38), note, font=f_sub, fill=(165, 185, 215, 255))

        bx1 = 560
        d.rounded_rectangle([bx1, by + 10, bx1 + max_w, by + 56], radius=12, fill=(32, 44, 76, 255))
        bw = max(16, int(max_w * max(0.05, min(1.0, pct / 100.0)) * bp))
        d.rounded_rectangle([bx1, by + 10, bx1 + bw, by + 56], radius=12, fill=(*col, 245))
        d.text((bx1 + max_w + 24, by + 14), val_txt, font=f_val, fill=(*col, int(255 * min(1.0, bp * 1.4))))
    return im


def render_allocation_chart_frame(t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]) -> Image.Image:
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([90, 152, 1830, 855], radius=24, fill=(15, 22, 42, 240), outline=(245, 180, 60, 195), width=2)

    f_ct = ImageFont.truetype(font_bold, 34)
    f_big = ImageFont.truetype(font_bold, 44)
    f_lbl = ImageFont.truetype(font_bold, 28)
    f_sub = ImageFont.truetype(font_reg, 23)

    d.text((136, 184), spec.get("chart_title", "核心—衛星反脆弱資產配置範例"), font=f_ct, fill=(255, 255, 255, 255))
    segs = spec.get("segments", [
        ("核心基石 (BTC / ETH)", 60, "長期核心部位，定期定額穿越牛熊", (255, 209, 102)),
        ("主題衛星 (RWA / AI / DePIN)", 25, "嚴選有真實現金流的主流敘事", (135, 128, 255)),
        ("穩定幣現金流緩衝", 15, "保留子彈，大跌時低吸不恐慌", (96, 228, 255)),
    ])

    # Segmented horizontal animated allocation bar
    p = ease_out_quart(min(1.0, t / 1.4))
    bar_x, bar_y, bar_w, bar_h = 136, 260, 1648, 86
    cur_x = bar_x
    for name, pct, desc, col in segs:
        sw = int(bar_w * (pct / 100.0) * p)
        if sw > 4:
            d.rounded_rectangle([cur_x, bar_y, cur_x + sw - 6, bar_y + bar_h], radius=12, fill=(*col, 245))
            if sw > 120:
                d.text((cur_x + 22, bar_y + 24), f"{pct}%", font=f_lbl, fill=(16, 18, 30, 255))
        cur_x += sw

    # Detail cards below
    card_w = 524
    for i, (name, pct, desc, col) in enumerate(segs[:3]):
        cp = ease_out_cubic(max(0.0, min(1.0, (t - 0.5 - i * 0.4) / 0.6)))
        if cp <= 0.01:
            continue
        cx = 136 + i * (card_w + 38)
        cy = 400 + int((1.0 - cp) * 35)
        a = int(255 * cp)
        d.rounded_rectangle([cx, cy, cx + card_w, cy + 390], radius=18, fill=(22, 32, 60, int(235 * cp)), outline=(*col, int(220 * cp)), width=2)
        d.text((cx + 28, cy + 28), f"{int(pct * cp)}%", font=f_big, fill=(*col, a))
        d.text((cx + 28, cy + 104), name, font=f_lbl, fill=(255, 255, 255, a))
        d.text((cx + 28, cy + 168), desc, font=f_sub, fill=(195, 212, 238, a))
    return im


def render_checklist_chart_frame(t: float, dur: float, font_bold: str, font_reg: str, spec: dict[str, Any]) -> Image.Image:
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([110, 152, 1810, 858], radius=24, fill=(15, 22, 42, 242), outline=(91, 82, 229, 200), width=2)

    f_ct = ImageFont.truetype(font_bold, 34)
    f_num = ImageFont.truetype(font_bold, 28)
    f_t = ImageFont.truetype(font_bold, 28)
    f_d = ImageFont.truetype(font_reg, 23)

    d.text((156, 182), spec.get("chart_title", "五大硬核檢核清單"), font=f_ct, fill=(255, 209, 102, 255))
    items = spec.get("items", [])
    for i, (title, desc) in enumerate(items[:5]):
        ip = ease_out_cubic(max(0.0, min(1.0, (t - 0.25 - i * 0.4) / 0.5)))
        if ip <= 0.01:
            continue
        iy = 250 + i * 114
        dx = int((1.0 - ip) * 40)
        a = int(255 * ip)
        d.rounded_rectangle([156 + dx, iy, 1764 + dx, iy + 96], radius=14, fill=(24, 34, 62, int(235 * ip)), outline=(80, 115, 185, int(190 * ip)), width=2)
        d.rounded_rectangle([176 + dx, iy + 20, 242 + dx, iy + 76], radius=10, fill=(245, 166, 35, a))
        d.text((192 + dx, iy + 29), f"0{i + 1}", font=f_num, fill=(16, 18, 28, a))
        d.text((266 + dx, iy + 14), title, font=f_t, fill=(255, 255, 255, a))
        d.text((266 + dx, iy + 54), desc, font=f_d, fill=(190, 208, 235, a))
    return im


def render_wealth_wave_chart_frame(t: float, dur: float, font_bold: str, font_reg: str) -> Image.Image:
    im = _dark_studio_bg()
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([60, 148, 1270, 865], radius=22, fill=(15, 22, 40, 240), outline=(60, 85, 135, 180), width=2)
    d.rounded_rectangle([1305, 148, 1860, 865], radius=22, fill=(18, 25, 45, 240), outline=(245, 166, 35, 200), width=2)

    f_ct = ImageFont.truetype(font_bold, 30)
    f_lbl = ImageFont.truetype(font_bold, 24)
    f_sm = ImageFont.truetype(font_reg, 21)
    f_big = ImageFont.truetype(font_bold, 66)

    d.text((96, 178), "加密市場結構演進：三輪財富浪潮動能對比", font=f_ct, fill=(255, 255, 255, 255))
    ox, oy, ax_w, ax_h = 140, 775, 1040, 490
    d.line([(ox, oy), (ox + ax_w, oy)], fill=(120, 145, 190, 200), width=3)
    d.line([(ox, oy), (ox, oy - ax_h)], fill=(120, 145, 190, 200), width=3)

    curve_p = ease_out_cubic(min(1.0, t / 3.0))
    pts = []
    n_samples = 160
    max_i = max(2, int(n_samples * curve_p))
    for i in range(max_i + 1):
        u = i / n_samples
        x = ox + int(u * ax_w)
        base_y = 0.08 + 0.62 * (u ** 1.18)
        wave = 0.14 * math.sin(u * math.pi * 5.2 - 0.6) * (0.65 + 0.35 * u)
        y = oy - int(max(0.05, min(0.95, base_y + wave)) * ax_h)
        pts.append((x, y))
    if len(pts) >= 2:
        d.line(pts, fill=(96, 228, 255, 255), width=6)

    for u, yr, desc, col, delay in [
        (0.16, "2017", "散戶 ICO 狂熱", (255, 130, 130), 0.6),
        (0.52, "2021", "DeFi / NFT 爆發", (150, 135, 255), 1.5),
        (0.88, "2024–2026", "華爾街 ETF × 機構制度化", (255, 209, 102), 2.4),
    ]:
        mp = ease_out_quart(max(0.0, min(1.0, (t - delay) / 0.5)))
        if mp <= 0.02:
            continue
        mx = ox + int(u * ax_w)
        base_y = 0.08 + 0.62 * (u ** 1.18)
        wave = 0.14 * math.sin(u * math.pi * 5.2 - 0.6) * (0.65 + 0.35 * u)
        my = oy - int(max(0.05, min(0.95, base_y + wave)) * ax_h)
        r = int(12 * mp)
        d.ellipse([mx - r, my - r, mx + r, my + r], fill=(*col, 255), outline=(255, 255, 255, 255), width=2)
        d.text((mx - 44, oy + 16), yr, font=f_lbl, fill=(*col, int(255 * mp)))
        bw = int(f_lbl.getlength(desc)) + 30
        bx = max(ox + 10, min(ox + ax_w - bw - 10, mx - bw // 2))
        by = max(230, my - 68)
        d.rounded_rectangle([bx, by, bx + bw, by + 44], radius=10, fill=(22, 32, 58, int(235 * mp)), outline=(*col, int(230 * mp)), width=2)
        d.text((bx + 15, by + 8), desc, font=f_lbl, fill=(255, 255, 255, int(255 * mp)))

    d.rounded_rectangle([1335, 178, 1830, 226], radius=10, fill=(217, 70, 50, 240))
    d.text((1362, 188), "2026 時事補充｜非書中原意", font=f_lbl, fill=(255, 255, 255, 255))

    k1p = ease_out_quart(max(0.0, min(1.0, (t - 1.6) / 1.3)))
    val1 = int(3000 * k1p)
    d.rounded_rectangle([1335, 260, 1830, 515], radius=16, fill=(26, 36, 66, 230), outline=(96, 228, 255, 180), width=2)
    d.text((1365, 286), "全球穩定幣總市值", font=f_lbl, fill=(170, 215, 245, 255))
    d.text((1365, 336), "$" + f"{val1:,}億+", font=f_big, fill=(96, 228, 255, 255))
    d.text((1365, 434), "跨境結算與鏈上美元基礎設施成形", font=f_sm, fill=(205, 220, 240, 255))

    k2p = ease_out_quart(max(0.0, min(1.0, (t - 2.8) / 1.3)))
    val2 = int(86 * k2p)
    d.rounded_rectangle([1335, 548, 1830, 825], radius=16, fill=(26, 36, 66, 230), outline=(255, 209, 102, 190), width=2)
    d.text((1365, 574), "機構投資人已進場或規劃配置", font=f_lbl, fill=(255, 220, 145, 255))
    d.text((1365, 624), f"{val2}%", font=f_big, fill=(255, 209, 102, 255))
    d.text((1365, 722), "從散戶投機全面走向華爾街制度化", font=f_sm, fill=(205, 220, 240, 255))
    return im


def render_broll_kenburns_frame(t: float, dur: float, bg_img: Image.Image, zoom_in: bool = True) -> Image.Image:
    p = max(0.0, min(1.0, t / max(0.1, dur)))
    scale = (1.0 + 0.08 * p) if zoom_in else (1.08 - 0.08 * p)
    sw, sh = int(W * scale), int(H * scale)
    resized = bg_img.resize((sw, sh), Image.Resampling.BILINEAR)
    x0, y0 = (sw - W) // 2, (sh - H) // 2
    return resized.crop((x0, y0, x0 + W, y0 + H)).convert("RGB")
