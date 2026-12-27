"""Silky 30fps visual renderers for 比特幣新手10堂課 第4堂 (MAX 綁銀行・台幣入金・買 USDT).

All animations use continuous per-frame easeOutCubic / easeOutQuart interpolation at 30fps.
No Unicode checkmarks (drawn as clean geometric vectors to prevent CJK tofu).
All layouts keep y > 880 clear for the paged dual-track subtitle bar.
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .series_studio_renderers import draw_fitted_text_box

W, H = 1920, 1080


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_quart(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 4


@lru_cache(maxsize=64)
def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def _draw_bg(title: str, subtitle: str, font_bold: str, accent: tuple[int, int, int] = (242, 153, 74)) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), (12, 16, 26))
    d = ImageDraw.Draw(img)
    for x in range(0, W, 96):
        d.line((x, 0, x, H), fill=(22, 29, 44), width=1)
    for y in range(0, H, 96):
        d.line((0, y, W, y), fill=(22, 29, 44), width=1)
    d.rectangle((0, 0, W, 8), fill=accent)
    d.rounded_rectangle((72, 34, 412, 82), radius=24, fill=(38, 28, 18), outline=accent, width=2)
    d.text((242, 58), "比特幣新手10堂課 · 第4堂", font=_font(font_bold, 24), fill=(255, 214, 138), anchor="mm")
    d.text((438, 36), title, font=_font(font_bold, 44), fill=(255, 255, 255))
    if subtitle:
        d.text((438, 92), subtitle, font=_font(font_bold, 24), fill=(165, 184, 210))
    return img, d


def _draw_check(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int, bg=(22, 163, 74)):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=bg)
    d.line(
        [(cx - int(r * 0.48), cy + int(r * 0.04)), (cx - int(r * 0.12), cy + int(r * 0.38)), (cx + int(r * 0.52), cy - int(r * 0.36))],
        fill=(255, 255, 255),
        width=max(3, r // 4),
    )


def render_bep04_chapter_divider_frame(
    ch_num: str,
    title: str,
    subtitle: str,
    progress_frac: float,
    t: float,
    dur: float,
    font_bold: str,
) -> np.ndarray:
    p = ease_out_quart(min(1.0, t / 0.75))
    img = Image.new("RGB", (W, H), (14, 18, 28))
    d = ImageDraw.Draw(img)
    for x in range(0, W, 120):
        d.line((x, 0, x, H), fill=(24, 31, 46), width=1)
    for y in range(0, H, 120):
        d.line((0, y, W, y), fill=(24, 31, 46), width=1)
    d.rectangle((0, 0, W, 10), fill=(242, 153, 74))

    bar_x1, bar_x2, bar_y = 140, W - 140, 120
    d.rounded_rectangle((bar_x1, bar_y, bar_x2, bar_y + 16), radius=8, fill=(32, 40, 58))
    fill_w = int((bar_x2 - bar_x1) * max(0.05, min(1.0, progress_frac * p)))
    d.rounded_rectangle((bar_x1, bar_y, bar_x1 + fill_w, bar_y + 16), radius=8, fill=(242, 153, 74))

    dy = int((1.0 - p) * 40)
    d.rounded_rectangle((140, 220 + dy, W - 140, 770 + dy), radius=32, fill=(20, 27, 42), outline=(242, 153, 74), width=4)
    d.rounded_rectangle((210, 278 + dy, 480, 344 + dy), radius=20, fill=(242, 153, 74))
    d.text((345, 311 + dy), ch_num, font=_font(font_bold, 34), fill=(18, 20, 26), anchor="mm")
    d.text((210, 392 + dy), title, font=_font(font_bold, 72), fill=(255, 255, 255))
    d.text((210, 510 + dy), subtitle, font=_font(font_bold, 36), fill=(255, 214, 138))
    d.text((210, 668 + dy), "比特幣新手10堂課 · 第4堂｜台灣 MAX 交易所實戰教學", font=_font(font_bold, 28), fill=(148, 163, 184))
    return np.asarray(img)


@lru_cache(maxsize=24)
def _load_rgb(path_str: str) -> Image.Image:
    return Image.open(path_str).convert("RGB")


def render_bep04_max_ui_callout_frame(
    img_path: str,
    step_badge: str,
    title: str,
    points: list[str],
    callout_box: tuple[float, float, float, float] | None,
    t: float,
    dur: float,
    font_bold: str,
) -> np.ndarray:
    """Display a REAL MAX App/Web UI screenshot with crisp side step cards & animated highlight."""
    img, d = _draw_bg(title, step_badge, font_bold, accent=(56, 189, 248))
    src = _load_rgb(img_path)
    sw, sh = src.size
    is_portrait = sh > sw

    if is_portrait:
        box_x1, box_y1, box_x2, box_y2 = 120, 150, 610, 860
        max_w, max_h = box_x2 - box_x1 - 24, box_y2 - box_y1 - 24
        scale = min(max_w / sw, max_h / sh)
        nw, nh = int(sw * scale), int(sh * scale)
        resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
        px = box_x1 + (box_x2 - box_x1 - nw) // 2
        py = box_y1 + (box_y2 - box_y1 - nh) // 2
        d.rounded_rectangle((px - 14, py - 14, px + nw + 14, py + nh + 14), radius=24, fill=(24, 31, 46), outline=(56, 189, 248), width=4)
        img.paste(resized, (px, py))
        if callout_box:
            cx1, cy1, cx2, cy2 = callout_box
            rx1, ry1 = px + int(cx1 * nw), py + int(cy1 * nh)
            rx2, ry2 = px + int(cx2 * nw), py + int(cy2 * nh)
            d.rounded_rectangle((rx1, ry1, rx2, ry2), radius=10, outline=(250, 204, 21), width=5)

        rx, rw = 670, 1170
        for idx, pt in enumerate(points[:4]):
            sp = ease_out_quart(max(0.0, min(1.0, (t - idx * 0.25) / 0.55)))
            dy = int((1.0 - sp) * 28)
            cy1 = 170 + idx * 165 + dy
            d.rounded_rectangle((rx, cy1, rx + rw, cy1 + 140), radius=20, fill=(20, 28, 44), outline=(56, 189, 248) if idx == 0 else (71, 85, 105), width=3)
            d.rounded_rectangle((rx + 22, cy1 + 36, rx + 90, cy1 + 104), radius=16, fill=(242, 153, 74))
            d.text((rx + 56, cy1 + 70), f"0{idx+1}", font=_font(font_bold, 32), fill=(15, 20, 30), anchor="mm")
            draw_fitted_text_box(d, (rx + 112, cy1 + 14, rx + rw - 24, cy1 + 126), pt, font_bold, fill=(248, 250, 252), start_size=32, min_size=18, max_lines=3)
    else:
        box_x1, box_y1, box_x2, box_y2 = 96, 142, 1824, 704
        max_w, max_h = box_x2 - box_x1 - 24, box_y2 - box_y1 - 24
        scale = min(max_w / sw, max_h / sh)
        nw, nh = int(sw * scale), int(sh * scale)
        resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
        px = box_x1 + (box_x2 - box_x1 - nw) // 2
        py = box_y1 + (box_y2 - box_y1 - nh) // 2
        d.rounded_rectangle((px - 10, py - 10, px + nw + 10, py + nh + 10), radius=18, fill=(24, 31, 46), outline=(242, 153, 74), width=4)
        img.paste(resized, (px, py))
        if callout_box:
            cx1, cy1, cx2, cy2 = callout_box
            rx1, ry1 = px + int(cx1 * nw), py + int(cy1 * nh)
            rx2, ry2 = px + int(cx2 * nw), py + int(cy2 * nh)
            d.rounded_rectangle((rx1, ry1, rx2, ry2), radius=10, outline=(250, 204, 21), width=6)

        n_pts = min(3, len(points))
        if n_pts > 0:
            gap = 24
            cw = (1728 - gap * (n_pts - 1)) // n_pts
            for idx, pt in enumerate(points[:n_pts]):
                sp = ease_out_quart(max(0.0, min(1.0, (t - idx * 0.22) / 0.5)))
                dy = int((1.0 - sp) * 20)
                cx = 96 + idx * (cw + gap)
                cy = 724 + dy
                d.rounded_rectangle((cx, cy, cx + cw, cy + 122), radius=16, fill=(20, 28, 44), outline=(56, 189, 248) if idx == 0 else (242, 153, 74), width=3)
                d.rounded_rectangle((cx + 16, cy + 32, cx + 74, cy + 90), radius=12, fill=(242, 153, 74))
                d.text((cx + 45, cy + 61), f"{idx+1}", font=_font(font_bold, 30), fill=(15, 20, 30), anchor="mm")
                draw_fitted_text_box(d, (cx + 88, cy + 12, cx + cw - 18, cy + 110), pt, font_bold, fill=(255, 255, 255), start_size=26, min_size=16, max_lines=3)

    return np.asarray(img)


def render_bep04_bank_timeline_frame(t: float, dur: float, font_bold: str) -> np.ndarray:
    """Silky 30fps animated timeline: MAX Bank Binding, 1 TWD Verification & 2-Day Activation."""
    img, d = _draw_bg("MAX 綁定銀行帳號與「1 元驗證」完整時間表", "2026 MAX 官方規則實查｜急不得，按表操課最穩", font_bold)
    steps = [
        ("DAY 0", "身分認證通過", "Lv.1/Lv.2 過關", "隔 1 工作日送銀行", (56, 189, 248)),
        ("DAY 1-2", "銀行審核＋1元", "現代財富科技匯入", "收到 NT$1 屬正常！", (245, 158, 11)),
        ("DAY 3-4", "2 天待啟用期", "銀行審核通過後", "強制等待 2 天開通", (168, 85, 247)),
        ("DAY 5+", "正式開通入金", "唯一本人活存帳號", "網銀／ATM 隨時轉", (34, 197, 94)),
    ]
    lp = ease_out_cubic(min(1.0, t / 1.4))
    lx1, lx2, ly = 180, 1740, 340
    d.line((lx1, ly, lx2, ly), fill=(45, 58, 82), width=10)
    d.line((lx1, ly, lx1 + int((lx2 - lx1) * lp), ly), fill=(242, 153, 74), width=10)

    cw, gap, start_x = 395, 38, 115
    for i, (day, title, sub1, sub2, col) in enumerate(steps):
        sp = ease_out_quart(max(0.0, min(1.0, (t - i * 0.35) / 0.6)))
        x = start_x + i * (cw + gap)
        cx = x + cw // 2
        r = int(34 * sp) + 4
        d.ellipse((cx - r, ly - r, cx + r, ly + r), fill=col, outline=(255, 255, 255), width=4)
        d.text((cx, ly), f"{i+1}", font=_font(font_bold, 30), fill=(12, 16, 26), anchor="mm")
        dy = int((1.0 - sp) * 35)
        cy1 = 410 + dy
        d.rounded_rectangle((x, cy1, x + cw, cy1 + 310), radius=22, fill=(20, 28, 44), outline=col, width=4)
        d.rounded_rectangle((x + 24, cy1 + 24, x + 184, cy1 + 74), radius=12, fill=col)
        d.text((x + 104, cy1 + 49), day, font=_font(font_bold, 26), fill=(12, 16, 26), anchor="mm")
        d.text((x + 24, cy1 + 102), title, font=_font(font_bold, 38), fill=(255, 255, 255))
        d.text((x + 24, cy1 + 168), sub1, font=_font(font_bold, 28), fill=(203, 213, 225))
        d.text((x + 24, cy1 + 216), sub2, font=_font(font_bold, 28), fill=(255, 214, 138))

    d.rounded_rectangle((115, 760, 1805, 845), radius=16, fill=(38, 26, 18), outline=(245, 158, 11), width=3)
    d.text((960, 802), "鐵律：銀行帳戶一經綁定即為「唯一出入金帳號」｜若綁定遠東商銀 Bankee，未來台幣出金免 30 元手續費！", font=_font(font_bold, 28), fill=(255, 224, 130), anchor="mm")
    return np.asarray(img)


def render_bep04_deposit_limits_frame(t: float, dur: float, font_bold: str) -> np.ndarray:
    """Silky 30fps animated MAX 2026 TWD deposit limits + 4 rejection pitfalls."""
    img, d = _draw_bg("MAX 台幣入金限額（2026 最新）與 4 大退件地雷", "Lv.2 才可操作台幣出入金｜MAX 入金手續費 0 元", font_bold, accent=(56, 189, 248))
    p = ease_out_quart(min(1.0, t / 0.9))

    d.rounded_rectangle((84, 165, 980, 845), radius=24, fill=(20, 28, 44), outline=(56, 189, 248), width=3)
    d.text((124, 198), "新戶限額 vs 一般個人戶", font=_font(font_bold, 38), fill=(255, 255, 255))

    rows = [
        ("新戶單筆入金上限", "NT$" + f"{int(10 * p):,} 萬", 0.25, (245, 158, 11)),
        ("新戶每日入金上限", "NT$" + f"{int(10 * p):,} 萬", 0.25, (245, 158, 11)),
        ("註冊 31 天內累計", "NT$" + f"{int(300 * p):,} 萬", 0.65, (56, 189, 248)),
        ("一般戶單筆／每日", "150 萬 ／ 200 萬", 0.95, (34, 197, 94)),
    ]
    for idx, (lbl, val, frac, col) in enumerate(rows):
        ry = 278 + idx * 124
        d.text((124, ry), lbl, font=_font(font_bold, 28), fill=(203, 213, 225))
        d.text((936, ry), val, font=_font(font_bold, 34), fill=col, anchor="ra")
        d.rounded_rectangle((124, ry + 50, 936, ry + 84), radius=12, fill=(32, 42, 62))
        bw = max(24, int((936 - 124) * frac * p))
        d.rounded_rectangle((124, ry + 50, 124 + bw, ry + 84), radius=12, fill=col)

    d.text((124, 782), "升級條件：開戶滿 31 天 ＋ 單月累計入金達 50 萬（次月1日永久升級）", font=_font(font_bold, 23), fill=(148, 163, 184))

    d.rounded_rectangle((1020, 165, 1836, 845), radius=24, fill=(34, 18, 24), outline=(244, 63, 94), width=3)
    d.text((1060, 198), "4 大地雷：轉了會失敗！", font=_font(font_bold, 38), fill=(254, 205, 211))

    traps = [
        ("地雷 1｜用未綁定帳號轉帳", "就算也是你本人的另一間銀行，一樣會被退！"),
        ("地雷 2｜臨櫃現金匯款", "無法辨識匯款帳號，系統直接攔截不入帳。"),
        ("地雷 3｜家人朋友代轉", "非本人帳戶涉嫌洗錢防制，嚴格退件。"),
        ("地雷 4｜企業網銀／第三方支付", "一律不受理！退款等 1-3 工作天再扣 30 元。"),
    ]
    for idx, (tt, td) in enumerate(traps):
        sp = ease_out_quart(max(0.0, min(1.0, (t - idx * 0.28) / 0.55)))
        dy = int((1.0 - sp) * 24)
        ty = 278 + idx * 134 + dy
        d.rounded_rectangle((1056, ty, 1800, ty + 114), radius=16, fill=(48, 24, 34), outline=(244, 63, 94), width=2)
        d.text((1084, ty + 18), tt, font=_font(font_bold, 30), fill=(253, 164, 175))
        d.text((1084, ty + 62), td, font=_font(font_bold, 24), fill=(241, 245, 249))

    return np.asarray(img)


def render_bep04_fee_calculator_frame(t: float, dur: float, font_bold: str) -> np.ndarray:
    """Silky 30fps animated fee comparison for NT$10,000 USDT purchase on MAX VIP 0."""
    img, d = _draw_bg("實算給你看：買 NT$10,000 USDT 手續費差多少？", "2026 MAX VIP 0 官方費率（Maker 0.08% ／ Taker 0.16%）", font_bold, accent=(34, 197, 94))
    items = [
        ("① 市價吃單 (Taker 0.16%)", 16.0, "立刻成交・手續費最貴", (244, 63, 94)),
        ("② 限價掛單 (Maker 0.08%)", 8.0, "進掛單簿・直接省一半！", (245, 158, 11)),
        ("③ 掛單 + 推薦碼 31497255 (8折 0.064%)", 6.4, "註冊6個月內自動打8折", (56, 189, 248)),
        ("④ 掛單 + 推薦碼 + MAX Token (再7折 0.0448%)", 4.48, "終極省錢・不到 5 塊錢！", (34, 197, 94)),
    ]
    max_fee = 16.0
    for idx, (label, fee, note, col) in enumerate(items):
        sp = ease_out_quart(max(0.0, min(1.0, (t - idx * 0.25) / 0.85)))
        y = 185 + idx * 158
        d.rounded_rectangle((96, y, 1824, y + 136), radius=20, fill=(20, 28, 44), outline=col, width=3)
        d.text((132, y + 20), label, font=_font(font_bold, 34), fill=(255, 255, 255))
        d.text((1784, y + 20), "NT$" + f"{fee * sp:.2f}", font=_font(font_bold, 44), fill=col, anchor="ra")
        bx1, bx2, by1, by2 = 132, 1380, y + 78, y + 112
        d.rounded_rectangle((bx1, by1, bx2, by2), radius=12, fill=(32, 42, 62))
        bw = max(24, int((bx2 - bx1) * (fee / max_fee) * sp))
        d.rounded_rectangle((bx1, by1, bx1 + bw, by2), radius=12, fill=col)
        d.text((1410, y + 78), note, font=_font(font_bold, 26), fill=(203, 213, 225))

    d.rounded_rectangle((96, 822, 1824, 872), radius=12, fill=(18, 42, 32), outline=(34, 197, 94), width=2)
    d.text((960, 847), "提醒：限價單若把買價設得比賣一還高而「立刻成交」，系統會改收 0.16% 吃單手續費！", font=_font(font_bold, 26), fill=(134, 239, 172), anchor="mm")
    return np.asarray(img)


def render_bep04_usdt_network_fees_frame(t: float, dur: float, font_bold: str) -> np.ndarray:
    """Silky 30fps animated 2026 MAX official USDT withdrawal network fee ranking."""
    img, d = _draw_bg("老莫實查：2026 MAX 提領 USDT 六大網路費用對比", "最低提領門檻皆為 6 USDT｜別再憑舊印象選最貴的 TRC20！", font_bold, accent=(250, 204, 21))
    nets = [
        ("TRON (TRC20)", 3.00, "最貴！約 NT$95，舊觀念要更新", (244, 63, 94)),
        ("Ethereum (ERC20)", 0.40, "約 NT$13，主網較慢", (249, 115, 22)),
        ("Arbitrum One", 0.11, "約 NT$3.5｜轉 OKX 超推！", (56, 189, 248)),
        ("Polygon (MATIC)", 0.02, "約 NT$0.6｜省錢首選！", (34, 197, 94)),
        ("BNB Smart Chain (BEP20)", 0.02, "約 NT$0.6｜省錢首選！", (34, 197, 94)),
        ("Avalanche C-Chain", 0.00, "0 USDT 免提領費！", (16, 185, 129)),
    ]
    max_v = 3.0
    for idx, (name, fee, note, col) in enumerate(nets):
        sp = ease_out_quart(max(0.0, min(1.0, (t - idx * 0.18) / 0.75)))
        y = 166 + idx * 106
        d.rounded_rectangle((96, y, 1824, y + 88), radius=16, fill=(20, 28, 44), outline=col if idx in (0, 2, 3) else (51, 65, 85), width=3)
        d.text((130, y + 24), name, font=_font(font_bold, 30), fill=(255, 255, 255))
        bx1, bx2 = 580, 1240
        d.rounded_rectangle((bx1, y + 28, bx2, y + 60), radius=10, fill=(32, 42, 62))
        bw = max(18, int((bx2 - bx1) * max(0.03, fee / max_v) * sp))
        d.rounded_rectangle((bx1, y + 28, bx1 + bw, y + 60), radius=10, fill=col)
        fee_txt = f"{fee * sp:.2f} USDT" if fee > 0 else "0 USDT"
        d.text((1272, y + 24), fee_txt, font=_font(font_bold, 32), fill=col)
        d.text((1800, y + 28), note, font=_font(font_bold, 25), fill=(203, 213, 225), anchor="ra")

    d.rounded_rectangle((96, 812, 1824, 868), radius=14, fill=(38, 28, 16), outline=(250, 204, 21), width=2)
    d.text((960, 840), "老莫鐵律：發送與接收網路必須 100% 相同 ＋ 第一次轉新地址務必先轉 10 USDT 測試！", font=_font(font_bold, 27), fill=(254, 240, 138), anchor="mm")
    return np.asarray(img)


def render_bep04_four_checkpoints_frame(t: float, dur: float, font_bold: str) -> np.ndarray:
    """Silky 30fps animated 4-checkpoint final self-verification grid."""
    img, d = _draw_bg("實作四檢查點：照著打勾，代表第 4 堂完全過關！", "完成這四步，就可以安心迎接第 5 堂《OKX 開戶與跨所買 BTC》", font_bold, accent=(34, 197, 94))
    cards = [
        ("檢查點 1｜銀行驗證完成", "已收到現代財富科技 1 元驗證，\n且度過 2 天待啟用期，只用本人綁定戶轉帳。", (245, 158, 11)),
        ("檢查點 2｜手續費折扣開啟", "已在「帳號→分享推薦連結」綁定 31497255\n（享 6 個月 8 折），可再加開 MAX Token 折抵。", (56, 189, 248)),
        ("檢查點 3｜首筆限價 USDT 成交", "已小額台幣入金並用「限價掛單」買到 USDT，\n錢包餘額正確入帳、省下吃單手續費。", (34, 197, 94)),
        ("檢查點 4｜防駭護盾全面鎖上", "已開啟 Google 2FA ＋「新地址提幣防護」\n（24 小時冷靜期），絕不聽信私訊代操。", (168, 85, 247)),
    ]
    cw, ch = 840, 315
    positions = [(96, 168), (984, 168), (96, 520), (984, 520)]
    for idx, ((x, y), (title, body, col)) in enumerate(zip(positions, cards)):
        sp = ease_out_quart(max(0.0, min(1.0, (t - idx * 0.35) / 0.6)))
        dy = int((1.0 - sp) * 30)
        d.rounded_rectangle((x, y + dy, x + cw, y + ch + dy), radius=24, fill=(20, 28, 44), outline=col, width=4)
        _draw_check(d, x + 58, y + 64 + dy, 30, bg=col)
        d.text((x + 106, y + 40 + dy), title, font=_font(font_bold, 38), fill=(255, 255, 255))
        for li, line in enumerate(body.split("\n")):
            d.text((x + 42, y + 136 + li * 54 + dy), line, font=_font(font_bold, 30), fill=(203, 213, 225))
    return np.asarray(img)


def render_bep04_broll_kenburns_frame(
    img_path: str,
    badge: str,
    headline: str,
    t: float,
    dur: float,
    font_bold: str,
) -> np.ndarray:
    """Silky 30fps Ken Burns photo cutaway with subtle warm-dark vignette."""
    src = _load_rgb(img_path)
    frac = min(1.0, t / max(0.1, dur))
    zoom = 1.0 + 0.08 * frac
    sw, sh = src.size
    target_ar = W / float(H)
    if sw / float(sh) > target_ar:
        nh = int(sh / zoom)
        nw = int(nh * target_ar)
    else:
        nw = int(sw / zoom)
        nh = int(nw / target_ar)
    cx, cy = sw // 2, sh // 2
    crop = src.crop((max(0, cx - nw // 2), max(0, cy - nh // 2), min(sw, cx + nw // 2), min(sh, cy + nh // 2)))
    frame = crop.resize((W, H), Image.Resampling.LANCZOS)
    arr = np.asarray(frame, dtype=np.float32) * 0.72
    img = Image.fromarray(arr.astype(np.uint8))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 8), fill=(242, 153, 74))
    d.rounded_rectangle((72, 42, 72 + int(_font(font_bold, 28).getlength(badge)) + 48, 96), radius=14, fill=(242, 153, 74))
    d.text((96, 52), badge, font=_font(font_bold, 28), fill=(15, 20, 30))
    if headline:
        d.rounded_rectangle((72, 114, 72 + int(_font(font_bold, 42).getlength(headline)) + 52, 186), radius=14, fill=(14, 18, 28))
        d.text((98, 126), headline, font=_font(font_bold, 42), fill=(255, 255, 255))
    return np.asarray(img)


def render_bep04_laomo_desk_frame(
    laomo_rgb: np.ndarray,
    card_title: str,
    bullets: list[str],
    t: float,
    dur: float,
    font_bold: str,
) -> np.ndarray:
    """Genuine 老莫分析 Forensics Desk v2: left half 30fps Laomo video, right half stepped dark-gold data cards."""
    img = Image.new("RGB", (W, H), (14, 17, 24))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 8), fill=(212, 162, 34))
    lv = Image.fromarray(laomo_rgb).convert("RGB")
    lv = ImageOps.fit(lv, (860, 740), centering=(0.5, 0.35))
    img.paste(lv, (64, 108))
    d.rounded_rectangle((62, 106, 926, 850), radius=18, outline=(212, 162, 34), width=4)
    d.rounded_rectangle((84, 126, 314, 176), radius=12, fill=(212, 162, 34))
    d.text((199, 151), "老莫分析 · 實戰心法", font=_font(font_bold, 24), fill=(14, 17, 24), anchor="mm")

    rx, rw = 968, 888
    d.text((rx, 114), card_title, font=_font(font_bold, 44), fill=(255, 224, 130))
    for idx, btxt in enumerate(bullets[:4]):
        sp = ease_out_quart(max(0.0, min(1.0, (t - idx * 0.45) / 0.6)))
        dy = int((1.0 - sp) * 28)
        cy = 196 + idx * 162 + dy
        d.rounded_rectangle((rx, cy, rx + rw, cy + 138), radius=18, fill=(24, 29, 42), outline=(212, 162, 34) if idx == 0 else (71, 85, 105), width=3)
        d.rounded_rectangle((rx + 20, cy + 36, rx + 76, cy + 92), radius=12, fill=(212, 162, 34))
        d.text((rx + 48, cy + 64), f"{idx+1}", font=_font(font_bold, 30), fill=(14, 17, 24), anchor="mm")
        d.text((rx + 96, cy + 44), btxt, font=_font(font_bold, 32), fill=(248, 250, 252))

    return np.asarray(img)
