"""Bespoke 30fps continuous eased visualizers for 2027 BTC & ETH Bear Bottom Deep Dive.

Includes:
- Chapter divider with animated radial pulse & emerald-gold bar
- Ken Burns B-roll photo renderer with top/bottom cinematic vignettes & HUD
- 6-Indicator Historical Bear Bottom Scorecard (2015 / 2018 / 2022 vs Dec 2026)
- BTC Realized Price & Bitfinex Alpha 8-Day / 90% Drawdown Proof Chart
- Institutional vs Newly Mined BTC Supply Shock Chart (21Shares 2026)
- ETH Price vs Fundamentals Extreme Divergence Dashboard (MVRV 0.61 + 44.21M Staked + 74% RWA + Glamsterdam)
- 2027-2028 Recovery Timeline & BTC / ETH Target Price Range Roadmap (with clear non-financial-advice disclaimer)
- Genuine Laomo v2 Desk (explain-grey_mci30.mp4 + stepped TV reveal cards)
"""
from __future__ import annotations

import math
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080

BG_DARK = (9, 13, 24)
CARD_BG = (17, 25, 44)
CARD_BG_ALT = (22, 33, 56)
BORDER = (52, 74, 114)
GOLD = (255, 206, 62)
EMERALD = (42, 232, 152)
CYAN = (68, 224, 255)
CRIMSON = (238, 66, 86)
PURPLE = (168, 122, 255)
WHITE = (248, 250, 255)
MUTED = (164, 180, 206)


def ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def ease_out_quart(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 4


_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    key = (path, size)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(path, size)
    return _FONT_CACHE[key]


def _draw_canvas_bg() -> Image.Image:
    img = Image.new("RGB", (W, H), BG_DARK)
    d = ImageDraw.Draw(img)
    for x in range(0, W, 80):
        d.line([(x, 0), (x, H)], fill=(15, 22, 38), width=1)
    for y in range(0, H, 80):
        d.line([(0, y), (W, y)], fill=(15, 22, 38), width=1)
    # Subtle top accent glow strip
    d.rectangle([0, 0, W, 5], fill=GOLD)
    return img


def _draw_chart_header(d: ImageDraw.ImageDraw, kicker: str, headline: str, badge: str, fb: str, fr: str) -> None:
    f_k = _font(fb, 24)
    f_h = _font(fb, 44)
    f_b = _font(fb, 24)

    kw = int(f_k.getlength(kicker)) + 34
    d.rounded_rectangle([64, 28, 64 + kw, 66], radius=10, fill=(24, 42, 74), outline=CYAN, width=2)
    d.text((81, 33), kicker, font=f_k, fill=CYAN)

    if badge:
        bw = int(f_b.getlength(badge)) + 36
        bx = W - 64 - bw
        d.rounded_rectangle([bx, 28, bx + bw, 68], radius=10, fill=(28, 62, 46), outline=EMERALD, width=2)
        d.text((bx + 18, 34), badge, font=f_b, fill=EMERALD)

    d.text((64, 80), headline, font=f_h, fill=WHITE)
    d.line([(64, 140), (W - 64, 140)], fill=(40, 58, 92), width=2)


def render_be_chapter_divider_frame(
    t: float,
    dur: float,
    chapter_num: str,
    title: str,
    subtitle: str,
    fb: str,
    fr: str,
) -> Image.Image:
    img = _draw_canvas_bg()
    d = ImageDraw.Draw(img)
    p = ease_out_quart(min(1.0, t / 0.85))
    pulse = 0.5 + 0.5 * math.sin(t * 2.6)

    for i in range(4):
        r = int(200 + i * 135 + pulse * 16)
        col = (18 + i * 3, 36 + i * 4, 48 + i * 5)
        d.ellipse([W // 2 - r, H // 2 - r, W // 2 + r, H // 2 + r], outline=col, width=2)

    bar_w = int(1020 * p)
    d.rounded_rectangle([W // 2 - bar_w // 2, 348, W // 2 + bar_w // 2, 356], radius=4, fill=EMERALD)

    f_num = _font(fb, 36)
    f_title = _font(fb, 74)
    f_sub = _font(fr, 38)

    nw = int(f_num.getlength(chapter_num)) + 60
    ny = int(260 + (1.0 - p) * 28)
    d.rounded_rectangle([W // 2 - nw // 2, ny, W // 2 + nw // 2, ny + 62], radius=14, fill=(22, 54, 46), outline=GOLD, width=2)
    d.text((W // 2 - int(f_num.getlength(chapter_num)) // 2, ny + 9), chapter_num, font=f_num, fill=GOLD)

    ty = int(392 + (1.0 - p) * 32)
    tw = int(f_title.getlength(title))
    d.text((W // 2 - tw // 2 + 3, ty + 4), title, font=f_title, fill=(0, 0, 0))
    d.text((W // 2 - tw // 2, ty), title, font=f_title, fill=WHITE)

    if subtitle:
        sy = int(500 + (1.0 - p) * 24)
        sw = int(f_sub.getlength(subtitle))
        d.text((W // 2 - sw // 2, sy), subtitle, font=f_sub, fill=CYAN)

    return img


def render_be_broll_kenburns_frame(
    src_img: Image.Image,
    t: float,
    dur: float,
    kicker: str,
    headline: str,
    badge: str,
    fb: str,
    zoom_dir: int = 1,
) -> Image.Image:
    prog = max(0.0, min(1.0, t / max(0.1, dur)))
    scale = (1.02 + 0.08 * prog) if zoom_dir >= 0 else (1.10 - 0.08 * prog)
    sw, sh = src_img.size
    crop_w = int(sw / scale)
    crop_h = int(sh / scale)
    pan_x = int((sw - crop_w) * (0.35 + 0.30 * prog))
    pan_y = (sh - crop_h) // 2
    cropped = src_img.crop((pan_x, pan_y, pan_x + crop_w, pan_y + crop_h)).resize((W, H), Image.Resampling.BILINEAR)

    arr = np.asarray(cropped, dtype=np.float32)
    grad_h = 200
    y_grad = np.linspace(0.24, 1.0, grad_h, dtype=np.float32)[:, None, None]
    arr[:grad_h] *= y_grad
    bot_h = 230
    b_grad = np.linspace(1.0, 0.28, bot_h, dtype=np.float32)[:, None, None]
    arr[H - bot_h :] *= b_grad
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    d = ImageDraw.Draw(out)
    f_k = _font(fb, 24)
    f_h = _font(fb, 38)
    f_b = _font(fb, 24)

    if kicker:
        kw = int(f_k.getlength(kicker)) + 32
        d.rounded_rectangle([54, 28, 54 + kw, 66], radius=10, fill=(14, 24, 44), outline=GOLD, width=2)
        d.text((70, 34), kicker, font=f_k, fill=GOLD)
    if badge:
        bw = int(f_b.getlength(badge)) + 34
        bx = W - 54 - bw
        d.rounded_rectangle([bx, 28, bx + bw, 66], radius=10, fill=(18, 48, 38), outline=EMERALD, width=2)
        d.text((bx + 17, 34), badge, font=f_b, fill=EMERALD)
    if headline:
        d.text((56, 78), headline, font=f_h, fill=(0, 0, 0))
        d.text((54, 76), headline, font=f_h, fill=WHITE)
    return out


def render_be_historical_scorecard_frame(
    t: float,
    dur: float,
    kicker: str,
    headline: str,
    badge: str,
    fb: str,
    fr: str,
    highlight_row: int = -1,
) -> Image.Image:
    """6-Indicator Historical Bear Bottom Scorecard: 2015 / 2018 / 2022 vs Dec 2026."""
    img = _draw_canvas_bg()
    d = ImageDraw.Draw(img)
    _draw_chart_header(d, kicker, headline, badge, fb, fr)

    rows = [
        ("BTC 距前高回撤", "-84%", "-83%", "-77%", "約 -59%", "● 還亮·跌深"),
        ("跌破已實現價格", "已跌破", "已跌破", "已跌破", "$51.1K > 成本線", "○ 已熄·站回"),
        ("BTC MVRV Z-Score", "-0.25", "-0.40", "-0.18", "+0.05 ~ +0.058", "○ 已熄·轉正"),
        ("BTC NUPL 情緒", "-0.20 (投降)", "-0.35 (投降)", "-0.19 (投降)", "已轉正", "○ 已熄·轉正"),
        ("恐懼與貪婪指數", "9 (極度恐懼)", "8 (極度恐懼)", "6 (極度恐懼)", "19 (極度恐懼)", "● 還亮"),
        ("ETH MVRV 估值", "—", "0.58", "0.60", "0.834", "● 還亮·<1"),
    ]

    cols_x = [68, 420, 675, 930, 1190, 1635]
    headers = ["核心牛熊指標", "2015 大底", "2018 大底", "2022 大底", "2026 年 12 月 (現在)", "訊號狀態"]

    f_th = _font(fb, 26)
    f_td = _font(fb, 26)
    f_val = _font(fb, 28)
    f_st = _font(fb, 24)

    # Table header bar
    d.rounded_rectangle([64, 164, W - 64, 218], radius=12, fill=(24, 38, 66), outline=BORDER, width=2)
    for cx, htxt in zip(cols_x, headers):
        col = GOLD if "2026" in htxt else (EMERALD if "訊號" in htxt else CYAN)
        d.text((cx + 10, 176), htxt, font=f_th, fill=col)

    y0 = 232
    row_h = 98
    for idx, (name, y15, y18, y22, now_v, status) in enumerate(rows):
        p = ease_out_cubic(max(0.0, min(1.0, (t - idx * 0.22) / 0.55)))
        if p <= 0.01:
            continue
        ry = y0 + idx * row_h + int((1.0 - p) * 24)
        is_hl = (highlight_row == idx)
        bg = (26, 46, 70) if is_hl else (CARD_BG if idx % 2 == 0 else CARD_BG_ALT)
        out_c = GOLD if is_hl else BORDER
        d.rounded_rectangle([64, ry, W - 64, ry + 84], radius=12, fill=bg, outline=out_c, width=3 if is_hl else 1)

        d.text((cols_x[0] + 10, ry + 26), name, font=f_td, fill=WHITE)
        d.text((cols_x[1] + 10, ry + 26), y15, font=f_td, fill=MUTED)
        d.text((cols_x[2] + 10, ry + 26), y18, font=f_td, fill=MUTED)
        d.text((cols_x[3] + 10, ry + 26), y22, font=f_td, fill=MUTED)

        # Highlighted Dec 2026 column box
        d.rounded_rectangle([cols_x[4] - 4, ry + 10, cols_x[5] - 24, ry + 74], radius=10, fill=(32, 46, 36), outline=GOLD, width=2)
        d.text((cols_x[4] + 14, ry + 24), now_v, font=f_val, fill=GOLD)

        # Glowing green status badge
        pill_x = cols_x[5] + 4
        lit = status.startswith("●")
        pill_fill = (92, 58, 10) if lit else (14, 62, 58)
        pill_out = GOLD if lit else EMERALD
        d.rounded_rectangle([pill_x, ry + 16, W - 82, ry + 68], radius=22, fill=pill_fill, outline=pill_out, width=2)
        d.ellipse([pill_x + 14, ry + 34, pill_x + 30, ry + 50], fill=pill_out)
        d.text((pill_x + 40, ry + 26), status, font=f_st, fill=WHITE)

    # Bottom summary strip
    sp = ease_out_cubic(max(0.0, min(1.0, (t - 1.4) / 0.6)))
    if sp > 0.05:
        d.rounded_rectangle([64, 830, W - 64, 886], radius=12, fill=(22, 54, 42), outline=EMERALD, width=2)
        f_sum = _font(fb, 26)
        stxt = "結論：六顆亮3顆 — 回撤、恐懼19、ETH MVRV還亮；成本線、MVRV Z、NUPL已熄翻正"
        d.text((90, 844), stxt, font=f_sum, fill=EMERALD)

    return img


def render_be_realized_price_bars_frame(
    t: float,
    dur: float,
    kicker: str,
    headline: str,
    badge: str,
    fb: str,
    fr: str,
) -> Image.Image:
    """Bitfinex Alpha Realized Price empirical chart + BTC price vs cost basis gauge."""
    img = _draw_canvas_bg()
    d = ImageDraw.Draw(img)
    _draw_chart_header(d, kicker, headline, badge, fb, fr)

    # Left panel: 3 historical cycles showing 8-day drawdown completion %
    d.rounded_rectangle([64, 168, 1080, 868], radius=18, fill=CARD_BG, outline=BORDER, width=2)
    f_sec = _font(fb, 32)
    f_lbl = _font(fb, 28)
    f_small = _font(fr, 24)
    d.text((96, 194), "Bitfinex Alpha 實證：跌破已實現價格後 8 天內跌幅完成率", font=f_sec, fill=GOLD)
    d.text((96, 240), "歷史三次熊市一旦失守全市場平均成本，絕大部分恐慌賣壓立刻出清", font=f_small, fill=MUTED)

    bars = [
        ("2015 熊市大底", 91.0, "隨後盤整築底，啟動 2016–2017 主升段", CYAN),
        ("2018 熊市大底", 89.0, "投降賣壓集中釋放，4–5 個月後站回成本線", CYAN),
        ("2022 熊市大底", 90.0, "FTX 清洗後完成築底，隔年啟動大復甦", CYAN),
        ("2026 年 12 月 (現在)", 90.0, "已站回 $49,368–$49,548 成本線，差距仍薄", EMERALD),
    ]

    for i, (lbl, pct, desc, col) in enumerate(bars):
        p = ease_out_quart(max(0.0, min(1.0, (t - i * 0.28) / 0.85)))
        by = 304 + i * 134
        d.text((96, by), lbl, font=f_lbl, fill=WHITE if i < 3 else GOLD)
        val_txt = f"~{pct * p:.0f}%"
        d.text((950, by), val_txt, font=_font(fb, 32), fill=col)

        # Bar track
        d.rounded_rectangle([96, by + 44, 1036, by + 76], radius=12, fill=(28, 38, 62))
        fw = int(940 * (pct / 100.0) * p)
        if fw > 16:
            d.rounded_rectangle([96, by + 44, 96 + fw, by + 76], radius=12, fill=col)
        d.text((96, by + 84), desc, font=f_small, fill=MUTED if i < 3 else EMERALD)

    # Right panel: Current BTC Price vs Realized Price vs ATH vertical comparison
    d.rounded_rectangle([1114, 168, W - 64, 868], radius=18, fill=CARD_BG, outline=GOLD, width=2)
    d.text((1148, 194), "2026 年 12 月 BTC 關鍵價位對照", font=f_sec, fill=WHITE)

    levels = [
        ("2025/10 歷史前高", 126000, "$126,000", CRIMSON),
        ("全市場成本 (Realized)", 49430, "$49,368–$49,548", GOLD),
        ("目前比特幣價格", 51100, "$51,100", EMERALD),
        ("上一集價格區間", 45500, "$44,000–$47,000", CYAN),
    ]
    p_r = ease_out_quart(max(0.0, min(1.0, (t - 0.35) / 1.0)))
    for i, (lbl, val, vtxt, col) in enumerate(levels):
        ly = 276 + i * 138
        d.rounded_rectangle([1146, ly, W - 96, ly + 112], radius=14, fill=CARD_BG_ALT, outline=col, width=2)
        d.text((1170, ly + 14), lbl, font=_font(fb, 26), fill=MUTED)
        d.text((1170, ly + 52), vtxt, font=_font(fb, 34), fill=col)
        # Mini proportional bar
        bw = int(200 * (val / 126000.0) * p_r)
        d.rounded_rectangle([1590, ly + 62, 1790, ly + 84], radius=8, fill=(26, 36, 56))
        if bw > 10:
            d.rounded_rectangle([1590, ly + 62, 1590 + bw, ly + 84], radius=8, fill=col)

    return img


def render_be_institutional_supply_frame(
    t: float,
    dur: float,
    kicker: str,
    headline: str,
    badge: str,
    fb: str,
    fr: str,
) -> Image.Image:
    """21Shares Nov 2026 Institutional Absorption vs Newly Mined BTC Supply Chart."""
    img = _draw_canvas_bg()
    d = ImageDraw.Draw(img)
    _draw_chart_header(d, kicker, headline, badge, fb, fr)

    p = ease_out_quart(min(1.0, t / 1.25))

    # Top big KPI banner: 1.75M BTC absorbed since 2024
    d.rounded_rectangle([64, 166, W - 64, 304], radius=18, fill=(20, 34, 60), outline=GOLD, width=2)
    d.text((100, 186), "21Shares 2026 年底報告｜ETF + 上市企業 + 主權基金累計吸收量", font=_font(fb, 28), fill=CYAN)
    tot_btc = 175.0 * p
    d.text((100, 226), f"{tot_btc:.1f} 萬顆 BTC（自 2024 年至今持續鎖倉）", font=_font(fb, 48), fill=GOLD)

    # Bottom left vs right giant animated columns: 180,000 vs 122,000
    d.rounded_rectangle([64, 336, 1180, 868], radius=18, fill=CARD_BG, outline=BORDER, width=2)
    d.text((100, 362), "2026 熊市期間真實籌碼供需對決", font=_font(fb, 34), fill=WHITE)

    max_h = 310
    base_y = 780

    # Bar 1: Newly Mined 122,000 BTC
    h1 = int(max_h * (122.0 / 180.0) * p)
    d.rounded_rectangle([210, base_y - h1, 470, base_y], radius=14, fill=(96, 128, 178))
    d.text((210, base_y - h1 - 54), f"{int(122000 * p):,} BTC", font=_font(fb, 36), fill=CYAN)
    d.text((215, base_y + 18), "同期全網新挖出供給", font=_font(fb, 28), fill=MUTED)

    # Bar 2: Institutional Bought 180,000 BTC
    h2 = int(max_h * p)
    d.rounded_rectangle([650, base_y - h2, 910, base_y], radius=14, fill=EMERALD)
    d.text((645, base_y - h2 - 54), f"{int(180000 * p):,} BTC", font=_font(fb, 38), fill=GOLD)
    d.text((650, base_y + 18), "熊市期間機構淨買進", font=_font(fb, 28), fill=EMERALD)

    # Right takeaway box
    d.rounded_rectangle([1216, 336, W - 64, 868], radius=18, fill=(18, 44, 38), outline=EMERALD, width=3)
    d.text((1252, 372), "散戶恐慌砍倉", font=_font(fb, 36), fill=CRIMSON)
    d.text((1252, 424), "大資金默默掃貨", font=_font(fb, 42), fill=EMERALD)
    d.line([(1252, 492), (W - 100, 492)], fill=EMERALD, width=2)

    ratio = 147.5 * p
    d.text((1252, 520), "機構吸收率高達", font=_font(fb, 28), fill=MUTED)
    d.text((1252, 562), f"{ratio:.1f}%", font=_font(fb, 76), fill=GOLD)
    d.text((1252, 666), "每挖出 1 顆新比特幣", font=_font(fb, 30), fill=WHITE)
    d.text((1252, 712), "機構就收走 1.47 顆！", font=_font(fb, 34), fill=EMERALD)
    d.text((1252, 780), "這就是熊市底部籌碼徹底換手的鐵證", font=_font(fr, 26), fill=CYAN)

    return img


def render_be_eth_fundamentals_frame(
    t: float,
    dur: float,
    kicker: str,
    headline: str,
    badge: str,
    fb: str,
    fr: str,
) -> Image.Image:
    """ETH Price vs Fundamentals Extreme Divergence 4-Card Dashboard."""
    img = _draw_canvas_bg()
    d = ImageDraw.Draw(img)
    _draw_chart_header(d, kicker, headline, badge, fb, fr)

    cards = [
        (
            "ETH MVRV 估值冰點",
            0.834,
            "",
            " (4年最低)",
            "低於1代表以太幣持有人整體仍在帳面虧損\n比特幣帳面已轉正，以太幣落後一步",
            GOLD,
            True,
        ),
        (
            "質押鎖倉創新高",
            4460,
            "",
            " 萬顆 ETH",
            "高達 約36% 流通供給被長期質押鎖定\n持幣地址數年增 22.2%，達 2.13 億個",
            EMERALD,
            False,
        ),
        (
            "華爾街 RWA 霸主",
            74,
            "",
            "% 市佔率",
            "拿下全球 74% 代幣化美債與貨幣基金市佔\nBlackRock 推出可質押 ETHB、摩根大通上鏈",
            CYAN,
            False,
        ),
        (
            "2027/01/26 主網催化",
            3,
            "約 ",
            " 倍吞吐量",
            "Glamsterdam 主網升級暫定 1 月 26 日啟動\n接續 Hegota 升級，性能與費用全面進化",
            PURPLE,
            False,
        ),
    ]

    positions = [
        (64, 174, 938, 502),
        (982, 174, W - 64, 502),
        (64, 536, 938, 864),
        (982, 536, W - 64, 864),
    ]

    for i, ((title, val, pre, suf, desc, col, is_float), (x1, y1, x2, y2)) in enumerate(zip(cards, positions)):
        p = ease_out_quart(max(0.0, min(1.0, (t - i * 0.22) / 0.85)))
        dy = int((1.0 - p) * 26)
        d.rounded_rectangle([x1, y1 + dy, x2, y2 + dy], radius=18, fill=CARD_BG, outline=col, width=3)
        d.rounded_rectangle([x1, y1 + dy, x1 + 14, y2 + dy], radius=6, fill=col)

        d.text((x1 + 42, y1 + dy + 24), title, font=_font(fb, 30), fill=WHITE)
        vnum = f"{val * p:.2f}" if is_float else f"{int(val * p):,}"
        d.text((x1 + 42, y1 + dy + 78), f"{pre}{vnum}{suf}", font=_font(fb, 60), fill=col)

        lines = desc.split("\n")
        for li, ln in enumerate(lines):
            d.text((x1 + 42, y1 + dy + 178 + li * 42), ln, font=_font(fr, 27), fill=MUTED)

    return img


def render_be_2027_roadmap_prices_frame(
    t: float,
    dur: float,
    kicker: str,
    headline: str,
    badge: str,
    fb: str,
    fr: str,
) -> Image.Image:
    """2027-2028 Recovery Roadmap + Explicit BTC & ETH Target Price Ranges + Clear Disclaimer."""
    img = _draw_canvas_bg()
    d = ImageDraw.Draw(img)
    _draw_chart_header(d, kicker, headline, badge, fb, fr)

    stages = [
        (
            "STAGE 01｜2027 Q1 (1–3 月)",
            "築底清洗 ＋ ETH 升級點火",
            "BTC：$36,000 – $42,000",
            "ETH：$1,200 – $1,600",
            "最後槓桿清洗區＋1/26 Glamsterdam 升級\n渣打銀行稱 Q1 後將迎絕佳中期買點",
            CYAN,
        ),
        (
            "STAGE 02｜2027 Q2–Q4",
            "站回成本線 ＋ 主升修復",
            "BTC：$75,000 – $95,000",
            "ETH：$2,800 – $3,800",
            "Bitfinex 模型：4 月中至 7 月底站回成本線\n摩根士丹利樂觀情境上看 $105,000",
            GOLD,
        ),
        (
            "STAGE 03｜2028 減半週期",
            "減半前 12 個月歷史全漲",
            "BTC：$140,000 – $160,000",
            "ETH：$4,500 – $6,000",
            "ETF 回流＋降息環境＋RWA / 質押 ETF 爆發\n突破前高 $126,000，開啟新一輪主升段",
            EMERALD,
        ),
    ]

    # Animated horizontal connector line
    line_p = ease_out_cubic(min(1.0, t / 1.1))
    d.line([(160, 224), (160 + int(1600 * line_p), 224)], fill=GOLD, width=5)

    card_w = 570
    gap = 41
    x_start = 64
    for i, (st_lbl, st_title, btc_r, eth_r, note, col) in enumerate(stages):
        p = ease_out_quart(max(0.0, min(1.0, (t - i * 0.30) / 0.80)))
        cx = x_start + i * (card_w + gap)
        # Milestone node
        node_x = cx + card_w // 2
        d.ellipse([node_x - 16, 208, node_x + 16, 240], fill=col, outline=WHITE, width=3)

        cy = 266 + int((1.0 - p) * 28)
        d.rounded_rectangle([cx, cy, cx + card_w, cy + 520], radius=18, fill=CARD_BG, outline=col, width=3)
        d.rounded_rectangle([cx, cy, cx + card_w, cy + 58], radius=14, fill=(24, 38, 66))
        d.text((cx + 22, cy + 14), st_lbl, font=_font(fb, 26), fill=col)

        d.text((cx + 24, cy + 78), st_title, font=_font(fb, 32), fill=WHITE)

        # BTC Box
        d.rounded_rectangle([cx + 22, cy + 136, cx + card_w - 22, cy + 236], radius=12, fill=(36, 30, 20), outline=GOLD, width=2)
        d.text((cx + 38, cy + 148), "比特幣推演區間", font=_font(fb, 22), fill=MUTED)
        d.text((cx + 38, cy + 180), btc_r, font=_font(fb, 34), fill=GOLD)

        # ETH Box
        d.rounded_rectangle([cx + 22, cy + 254, cx + card_w - 22, cy + 354], radius=12, fill=(18, 36, 52), outline=CYAN, width=2)
        d.text((cx + 38, cy + 266), "以太幣推演區間", font=_font(fb, 22), fill=MUTED)
        d.text((cx + 38, cy + 298), eth_r, font=_font(fb, 34), fill=CYAN)

        for li, ln in enumerate(note.split("\n")):
            d.text((cx + 24, cy + 384 + li * 42), ln, font=_font(fr, 25), fill=MUTED)

    # Mandatory clear disclaimer bar
    d.rounded_rectangle([64, 816, W - 64, 882], radius=12, fill=(44, 22, 28), outline=CRIMSON, width=2)
    f_disc = _font(fb, 24)
    disc_txt = "重要聲明：以上目標價區間絕對不構成任何投資建議，純粹為根據歷史數據、鏈上指標與機構報告之個人推演，市場隨時可能出現意外。"
    d.text((92, 835), disc_txt, font=f_disc, fill=(255, 220, 220))

    return img


def render_be_laomo_desk_frame(
    laomo_arr: np.ndarray,
    t: float,
    dur: float,
    kicker: str,
    headline: str,
    kpi_val: float,
    kpi_prefix: str,
    kpi_unit: str,
    kpi_caption: str,
    bullets: Sequence[str],
    fb: str,
    fr: str,
) -> Image.Image:
    """Genuine Laomo Forensics Desk v2: left real mascot clip + right stepped TV data card."""
    img = _draw_canvas_bg()
    d = ImageDraw.Draw(img)

    # Left: Laomo clip inside broadcast studio monitor frame
    lw, lh = 760, 740
    src = Image.fromarray(laomo_arr)
    sw, sh = src.size
    target_ar = lw / lh
    src_ar = sw / sh
    if src_ar > target_ar:
        cw = int(sh * target_ar)
        cx = (sw - cw) // 2
        cropped = src.crop((cx, 0, cx + cw, sh)).resize((lw, lh), Image.Resampling.BILINEAR)
    else:
        ch = int(sw / target_ar)
        cy = (sh - ch) // 2
        cropped = src.crop((0, cy, sw, cy + ch)).resize((lw, lh), Image.Resampling.BILINEAR)

    d.rounded_rectangle([54, 114, 54 + lw + 12, 114 + lh + 12], radius=22, fill=(20, 30, 52), outline=GOLD, width=3)
    img.paste(cropped, (60, 120))

    # Top-left Laomo badge
    d.rounded_rectangle([74, 134, 344, 184], radius=12, fill=(14, 24, 42), outline=EMERALD, width=2)
    d.ellipse([90, 151, 106, 167], fill=EMERALD)
    d.text((116, 144), "老莫實戰紀律室", font=_font(fb, 26), fill=WHITE)

    # Right TV reveal card
    rx1, ry1, rx2, ry2 = 856, 114, W - 54, 866
    d.rounded_rectangle([rx1, ry1, rx2, ry2], radius=22, fill=CARD_BG, outline=CYAN, width=3)

    d.rounded_rectangle([rx1 + 32, ry1 + 28, rx1 + 420, ry1 + 70], radius=10, fill=(22, 46, 74), outline=CYAN, width=2)
    d.text((rx1 + 48, ry1 + 35), kicker, font=_font(fb, 24), fill=CYAN)

    d.text((rx1 + 32, ry1 + 92), headline, font=_font(fb, 42), fill=WHITE)

    # Animated KPI counter box
    p_kpi = ease_out_quart(min(1.0, t / 1.1))
    d.rounded_rectangle([rx1 + 32, ry1 + 168, rx2 - 32, ry1 + 326], radius=16, fill=(18, 38, 34), outline=EMERALD, width=2)
    val_str = f"{kpi_prefix}{kpi_val * p_kpi:,.0f}{kpi_unit}" if kpi_val >= 10 else f"{kpi_prefix}{kpi_val * p_kpi:.1f}{kpi_unit}"
    d.text((rx1 + 58, ry1 + 186), val_str, font=_font(fb, 66), fill=GOLD)
    d.text((rx1 + 58, ry1 + 272), kpi_caption, font=_font(fr, 26), fill=EMERALD)

    # Stepped bullets reveal
    step_t = max(0.8, (dur - 1.2) / max(1, len(bullets)))
    for i, btxt in enumerate(bullets):
        bp = ease_out_cubic(max(0.0, min(1.0, (t - 0.5 - i * step_t * 0.55) / 0.55)))
        if bp <= 0.02:
            continue
        by = ry1 + 364 + i * 116 + int((1.0 - bp) * 20)
        d.rounded_rectangle([rx1 + 32, by, rx2 - 32, by + 96], radius=14, fill=CARD_BG_ALT, outline=BORDER, width=2)
        d.rounded_rectangle([rx1 + 48, by + 24, rx1 + 98, by + 72], radius=10, fill=GOLD)
        d.text((rx1 + 61, by + 31), f"0{i + 1}", font=_font(fb, 26), fill=(12, 16, 28))
        d.text((rx1 + 118, by + 30), btxt, font=_font(fb, 30), fill=WHITE)

    return img
