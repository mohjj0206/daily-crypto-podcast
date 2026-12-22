"""Silky 30fps continuous-eased visual & chart renderers for 【幣看深潛】冷錢包防駭專題.

All statistical bars, timelines, address-diff animations, and Laomo TV-desk panels use
per-frame continuous easing (ease_out_cubic / ease_out_quart) at 1920x1080 @ 30fps.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080

BG_DARK = (9, 13, 24)
CARD_BG = (17, 24, 42)
CARD_BORDER = (46, 62, 98)
CYAN = (72, 218, 255)
GOLD = (255, 208, 64)
CRIMSON = (242, 62, 82)
EMERALD = (52, 216, 148)
WHITE = (248, 250, 255)
MUTED = (158, 174, 206)

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    key = (path, size)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(path, size)
    return _FONT_CACHE[key]


def ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def ease_out_quart(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 4


def _base_canvas(kicker: str, title: str, badge: str, fb: str, fr: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG_DARK)
    d = ImageDraw.Draw(img)
    for gx in range(0, W, 120):
        d.line([(gx, 0), (gx, H)], fill=(15, 22, 38), width=1)
    for gy in range(0, H, 120):
        d.line([(0, gy), (W, gy)], fill=(15, 22, 38), width=1)
    d.rectangle([0, 0, W, 6], fill=CRIMSON)
    f_k = _font(fb, 26)
    f_t = _font(fb, 46)
    f_b = _font(fb, 24)
    d.rounded_rectangle([64, 34, 64 + int(f_k.getlength(kicker)) + 36, 78], radius=10, fill=(28, 38, 64), outline=CYAN, width=2)
    d.text((82, 40), kicker, font=f_k, fill=CYAN)
    if badge:
        bw = int(f_b.getlength(badge)) + 36
        d.rounded_rectangle([W - 64 - bw, 34, W - 64, 78], radius=10, fill=(56, 20, 32), outline=CRIMSON, width=2)
        d.text((W - 64 - bw + 18, 42), badge, font=f_b, fill=(255, 196, 204))
    d.text((64, 92), title, font=f_t, fill=WHITE)
    d.line([(64, 158), (W - 64, 158)], fill=(38, 52, 82), width=2)
    return img, d


def _ambient_motion(img: Image.Image, t: float, dur: float) -> Image.Image:
    """Continuous motion for the whole beat (entrance easing alone ends in ~3s,
    leaving ~20s static). Moving scan sweep, drifting particles, pulsing
    corner brackets and a beat-progress rail keep every frame alive without
    covering text."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    prog = max(0.0, min(1.0, t / max(0.1, dur)))
    # diagonal scan sweep cycling every 6s
    sx = int(((t % 6.0) / 6.0) * (W + 600)) - 300
    for i in range(90):
        a = int(26 * (1 - i / 90))
        d.line([(sx - i * 3, 0), (sx - i * 3 - 260, H)], fill=(72, 218, 255, a), width=3)
    # drifting particles (deterministic)
    for i in range(46):
        px = (i * 397 + int(t * (14 + i % 5 * 6))) % W
        py = (i * 211 + int(t * (9 + i % 4 * 5))) % H
        r = 2 + (i % 3)
        tw = 60 + int(70 * (0.5 + 0.5 * math.sin(t * 2.2 + i)))
        d.ellipse([px - r, py - r, px + r, py + r], fill=(140, 220, 255, tw))
    # pulsing corner brackets
    pulse = 0.5 + 0.5 * math.sin(t * 2.6)
    bl = int(46 + 22 * pulse); ba = int(120 + 110 * pulse)
    for cx, cy, dx, dy in [(36,36,1,1),(W-36,36,-1,1),(36,H-36,1,-1),(W-36,H-36,-1,-1)]:
        d.line([(cx, cy), (cx + dx * bl, cy)], fill=(242, 62, 82, ba), width=5)
        d.line([(cx, cy), (cx, cy + dy * bl)], fill=(242, 62, 82, ba), width=5)
    # beat progress rail (bottom, above subtitle zone edge)
    d.rectangle([0, H - 10, W, H], fill=(20, 28, 48, 255))
    d.rectangle([0, H - 10, int(W * prog), H], fill=(242, 62, 82, 255))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def render_cw_chapter_divider_frame(
    t: float, dur: float, chapter_num: str, title: str, subtitle: str, fb: str, fr: str
) -> Image.Image:
    p = ease_out_quart(min(1.0, t / max(0.6, min(1.2, dur * 0.45))))
    img = Image.new("RGB", (W, H), (8, 11, 22))
    d = ImageDraw.Draw(img)
    for i in range(6):
        r = int((220 + i * 110) * (0.7 + 0.3 * p))
        col = (24 + i * 3, 18, 34 + i * 4)
        d.ellipse([W // 2 - r, H // 2 - r, W // 2 + r, H // 2 + r], outline=col, width=2)

    bar_w = int(960 * p)
    d.rounded_rectangle([W // 2 - bar_w // 2, 338, W // 2 + bar_w // 2, 346], radius=4, fill=CRIMSON)

    f_num = _font(fb, 36)
    f_title = _font(fb, 76)
    f_sub = _font(fr, 38)

    nw = int(f_num.getlength(chapter_num)) + 56
    ny = int(258 + (1.0 - p) * 28)
    d.rounded_rectangle([W // 2 - nw // 2, ny, W // 2 + nw // 2, ny + 60], radius=14, fill=(196, 30, 52), outline=GOLD, width=2)
    d.text((W // 2 - int(f_num.getlength(chapter_num)) // 2, ny + 8), chapter_num, font=f_num, fill=WHITE)

    ty = int(386 + (1.0 - p) * 32)
    tw = int(f_title.getlength(title))
    d.text((W // 2 - tw // 2 + 3, ty + 3), title, font=f_title, fill=(0, 0, 0))
    d.text((W // 2 - tw // 2, ty), title, font=f_title, fill=WHITE)

    if subtitle:
        sy = int(496 + (1.0 - p) * 24)
        sw = int(f_sub.getlength(subtitle))
        d.text((W // 2 - sw // 2, sy), subtitle, font=f_sub, fill=CYAN)

    return _ambient_motion(img, t, dur)


def render_cw_broll_kenburns_frame(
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
    scale = (1.03 + 0.15 * prog) if zoom_dir >= 0 else (1.18 - 0.15 * prog)
    sw, sh = src_img.size
    crop_w = int(sw / scale)
    crop_h = int(sh / scale)
    pan_x = int((sw - crop_w) * (0.22 + 0.56 * prog))
    pan_y = int((sh - crop_h) * (0.35 + 0.30 * prog))
    cropped = src_img.crop((pan_x, pan_y, pan_x + crop_w, pan_y + crop_h)).resize((W, H), Image.Resampling.BILINEAR)

    arr = np.asarray(cropped, dtype=np.float32)
    grad_h = 210
    y_grad = np.linspace(0.28, 1.0, grad_h, dtype=np.float32)[:, None, None]
    arr[:grad_h] *= y_grad
    bot_h = 220
    b_grad = np.linspace(1.0, 0.32, bot_h, dtype=np.float32)[:, None, None]
    arr[H - bot_h :] *= b_grad
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")

    d = ImageDraw.Draw(out)
    d.rectangle([0, 0, W, 5], fill=CRIMSON)
    f_k = _font(fb, 25)
    f_h = _font(fb, 40)
    f_b = _font(fb, 24)
    if kicker:
        kw = int(f_k.getlength(kicker)) + 32
        d.rounded_rectangle([54, 28, 54 + kw, 70], radius=10, fill=(14, 22, 40), outline=CYAN, width=2)
        d.text((70, 34), kicker, font=f_k, fill=CYAN)
    if badge:
        bw = int(f_b.getlength(badge)) + 32
        d.rounded_rectangle([W - 54 - bw, 28, W - 54, 70], radius=10, fill=(52, 16, 28), outline=CRIMSON, width=2)
        d.text((W - 54 - bw + 16, 35), badge, font=f_b, fill=(255, 200, 206))
    if headline:
        d.text((56, 84), headline, font=f_h, fill=(0, 0, 0))
        d.text((54, 82), headline, font=f_h, fill=WHITE)
    return out


def render_cw_cases_bar_chart_frame(t: float, dur: float, fb: str, fr: str) -> Image.Image:
    """Silky 30fps horizontal bar chart of verified 2025-2026 cold-wallet / poisoning thefts."""
    img, d = _base_canvas(
        "VERIFIED ON-CHAIN FORENSICS｜2025–2026",
        "近期冷錢包與鏈上巨額失竊真實紀錄（單位：億美元）",
        "公開追蹤案例",
        fb,
        fr,
    )
    items = [
        ("2025/02  Bybit 多簽冷錢包盲簽案", 15.0, "$15.0 億", CRIMSON, "惡意前端偽造 Safe 升級交易"),
        ("2026/01  硬體錢包社交工程巨案", 2.82, "$2.82 億", (255, 118, 66), "1,459 BTC + 205 萬 LTC 遭轉空"),
        ("2026/10  Ledger 經銷商硬體植入案", 0.91, "$0.91 億+", GOLD, "授權經銷商 CryptoBilis 偷裝晶片側錄"),
        ("2025/12  USDT 單筆地址投毒案", 0.50, "$0.50 億", CYAN, "交易紀錄複製貼上 4,999.995 萬 USDT"),
        ("2026/04  App Store 假 Ledger Live", 0.095, "$950 萬", (164, 138, 255), "官方商店假 App 數日內捲走 50 名用戶"),
    ]
    max_v = math.sqrt(15.0)
    f_lbl = _font(fb, 30)
    f_val = _font(fb, 34)
    f_note = _font(fr, 24)

    y0 = 200
    row_h = 128
    bar_x0 = 640
    bar_max_w = 960

    for idx, (label, val, val_str, col, note) in enumerate(items):
        delay = idx * 0.28
        p = ease_out_quart((t - delay) / 1.15)
        ry = y0 + idx * row_h
        d.rounded_rectangle([64, ry, W - 64, ry + 104], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
        d.text((92, ry + 16), label, font=f_lbl, fill=WHITE)
        d.text((92, ry + 60), note, font=f_note, fill=MUTED)

        bw = max(12, int(bar_max_w * (math.sqrt(val) / max_v) * p))
        d.rounded_rectangle([bar_x0, ry + 26, bar_x0 + bw, ry + 78], radius=10, fill=col)

        if p > 0.05:
            d.text((bar_x0 + bw + 20, ry + 30), val_str, font=f_val, fill=col)

    f_src = _font(fr, 22)
    d.text((64, 858), "資料來源：BlockSec、CoinDesk、Galaxy Research、Cointelegraph、BleepingComputer（2025–2026 公開鏈上追蹤）", font=f_src, fill=MUTED)
    return _ambient_motion(img, t, dur)


def render_cw_protection_boundary_frame(t: float, dur: float, fb: str, fr: str) -> Image.Image:
    """Two-column animated matrix: What a Cold Wallet Protects vs What It Cannot Stop."""
    img, d = _base_canvas(
        "SECURITY ARCHITECTURE｜冷錢包防線邊界",
        "冷錢包真正保護了什麼？又保護不了什麼？",
        "觀念先對齊",
        fb,
        fr,
    )
    left_items = [
        ("私鑰永不接觸網路", "簽名在離線安全晶片（Secure Element）內完成"),
        ("防範電腦木馬偷檔", "就算筆電中毒，駭客也讀不到硬體裡的私鑰"),
        ("防範交易所倒閉挪用", "資產直接寫在區塊鏈上，不再怕下一個 FTX"),
    ]
    right_items = [
        ("你親手複製貼上假地址", "地址投毒是合法轉帳，冷錢包只會照你指示簽名"),
        ("你親手簽署惡意授權", "Permit / 盲簽把動用權交給駭客合約，私鑰根本沒外洩"),
        ("助記詞外流或買到假貨", "誰拿到 24 個字誰就是主人，冷錢包鎖在保險箱也沒用"),
    ]
    f_col = _font(fb, 36)
    f_it = _font(fb, 30)
    f_desc = _font(fr, 25)

    p_l = ease_out_cubic(t / 0.9)
    lx = int(64 - (1.0 - p_l) * 60)
    d.rounded_rectangle([lx, 196, lx + 868, 840], radius=18, fill=(14, 34, 36), outline=EMERALD, width=3)
    d.text((lx + 36, 222), "✓ 冷錢包能擋住的攻擊", font=f_col, fill=EMERALD)
    d.line([(lx + 36, 278), (lx + 832, 278)], fill=(36, 98, 82), width=2)

    p_r = ease_out_cubic((t - 0.35) / 0.9)
    rx = int(988 + (1.0 - p_r) * 60)
    d.rounded_rectangle([rx, 196, rx + 868, 840], radius=18, fill=(40, 16, 26), outline=CRIMSON, width=3)
    d.text((rx + 36, 222), "✕ 冷錢包擋不住的人為與授權漏洞", font=f_col, fill=CRIMSON)
    d.line([(rx + 36, 278), (rx + 832, 278)], fill=(116, 38, 52), width=2)

    for i in range(3):
        pi = ease_out_quart((t - 0.45 - i * 0.45) / 0.8)
        if pi <= 0.01:
            continue
        yy = 308 + i * 168
        d.rounded_rectangle([lx + 32, yy, lx + 836, yy + 144], radius=12, fill=(20, 48, 50), outline=(48, 130, 106), width=1)
        d.text((lx + 56, yy + 18), "0" + str(i + 1) + ". " + left_items[i][0], font=f_it, fill=WHITE)
        d.text((lx + 56, yy + 72), left_items[i][1], font=f_desc, fill=(190, 232, 218))

        d.rounded_rectangle([rx + 32, yy, rx + 836, yy + 144], radius=12, fill=(56, 22, 34), outline=(156, 48, 66), width=1)
        d.text((rx + 56, yy + 18), "0" + str(i + 1) + ". " + right_items[i][0], font=f_it, fill=WHITE)
        d.text((rx + 56, yy + 72), right_items[i][1], font=f_desc, fill=(246, 198, 206))

    return _ambient_motion(img, t, dur)


def render_cw_address_poisoning_anatomy_frame(t: float, dur: float, fb: str, fr: str) -> Image.Image:
    """Silky 30fps animated hex-address diff illustrating Address Poisoning."""
    img, d = _base_canvas(
        "ATTACK #1 ANATOMY｜地址投毒運作解剖",
        "只看頭尾 4 碼？這就是 $5,000 萬與 $6,800 萬飛掉的瞬間",
        "Vanity Address 釣魚",
        fb,
        fr,
    )
    f_h = _font(fb, 30)
    f_hex = _font(fb, 42)
    f_step = _font(fb, 28)
    f_body = _font(fr, 24)

    real_head, real_mid, real_tail = "0xd9A1", "b0B1e1aE382DbDC898Ea68012FfcB285", "3a91"
    fake_head, fake_mid, fake_tail = "0xd9A1", "C3788D81257612E2581A6ea0aDa24485", "3a91"

    p2 = ease_out_quart((t - 1.2) / 1.0)
    p3 = ease_out_quart((t - 2.4) / 1.0)

    d.rounded_rectangle([64, 194, W - 64, 344], radius=16, fill=(14, 36, 40), outline=EMERALD, width=3)
    d.text((96, 210), "✓ 你的真實常用地址（原本轉過小額測試）", font=f_h, fill=EMERALD)
    x = 96
    for part, col in [(real_head, GOLD), (real_mid, WHITE), (real_tail, GOLD)]:
        d.text((x, 266), part, font=f_hex, fill=col)
        x += int(f_hex.getlength(part))

    if p2 > 0.02:
        ry = int(376 + (1.0 - p2) * 30)
        d.rounded_rectangle([64, ry, W - 64, ry + 150], radius=16, fill=(46, 16, 26), outline=CRIMSON, width=3)
        d.text((96, ry + 16), "✕ 駭客用算力偽造的「同頭尾毒地址」（混入你的交易紀錄）", font=f_h, fill=CRIMSON)
        x = 96
        mid_col = CRIMSON if (int(t * 4) % 2 == 0 and p3 > 0.5) else (255, 130, 146)
        for part, col in [(fake_head, GOLD), (fake_mid, mid_col), (fake_tail, GOLD)]:
            d.text((x, ry + 72), part, font=f_hex, fill=col)
            x += int(f_hex.getlength(part))

    steps = [
        ("STEP 1｜監控鏈上", "機器人盯上你的大額地址，幾秒內算出同頭尾假地址"),
        ("STEP 2｜零元投毒", "用極小額或 0 USDT 假轉帳，把毒地址塞進歷史紀錄第一筆"),
        ("STEP 3｜複製慘劇", "下次大額轉帳從紀錄複製、只核對頭尾，按下冷錢包確認即歸零"),
    ]
    for i, (st, sb) in enumerate(steps):
        ps = ease_out_cubic((t - 2.0 - i * 0.65) / 0.8)
        if ps <= 0.01:
            continue
        cx = 64 + i * 608
        cy = int(574 + (1.0 - ps) * 28)
        d.rounded_rectangle([cx, cy, cx + 576, cy + 240], radius=14, fill=CARD_BG, outline=GOLD if i == 2 else CARD_BORDER, width=2)
        d.text((cx + 28, cy + 24), st, font=f_step, fill=GOLD if i == 2 else CYAN)
        line1, line2 = sb[:18], sb[18:]
        d.text((cx + 28, cy + 84), line1, font=f_body, fill=WHITE)
        d.text((cx + 28, cy + 126), line2, font=f_body, fill=WHITE)
        if i == 2:
            d.text((cx + 28, cy + 180), "2025/12 單筆損失：$5,000 萬 USDT", font=f_body, fill=CRIMSON)
        elif i == 1:
            d.text((cx + 28, cy + 180), "2024/05 經典案例：$6,800 萬 WBTC", font=f_body, fill=MUTED)
        else:
            d.text((cx + 28, cy + 180), "GPU 幾秒內即可撞出頭尾 4–6 碼", font=f_body, fill=MUTED)

    return _ambient_motion(img, t, dur)


def render_cw_scam_sniffer_trend_frame(t: float, dur: float, fb: str, fr: str) -> Image.Image:
    """Silky 30fps Scam Sniffer 2024 vs 2025 Wallet Drainer phishing comparison."""
    img, d = _base_canvas(
        "SCAM SNIFFER ANNUAL DATA｜惡意簽名與釣魚清空器統計",
        "金額大降 83% 就安全了嗎？大戶「精準獵鯨」與盲簽更致命",
        "EVM 鏈上核實數據",
        fb,
        fr,
    )
    p = ease_out_quart(t / 1.4)
    f_yr = _font(fb, 34)
    f_big = _font(fb, 78)
    f_sub = _font(fr, 28)
    f_note = _font(fb, 28)

    d.rounded_rectangle([64, 200, 916, 650], radius=18, fill=(42, 18, 28), outline=CRIMSON, width=3)
    d.text((104, 228), "2024 年｜Wallet Drainer 全面爆發", font=f_yr, fill=(255, 190, 198))
    v24 = 4.94 * p
    d.text((104, 300), "$" + ("%.2f 億" % v24), font=f_big, fill=CRIMSON)
    d.text((104, 412), "受害地址：" + format(int(332000 * p), ",") + " 個（年增 +3.7%）", font=f_sub, fill=WHITE)
    d.text((104, 464), "單筆最高失竊：$5,548 萬美元", font=f_sub, fill=GOLD)
    d.text((104, 516), "百萬美元級大案：30 起", font=f_sub, fill=MUTED)
    d.rounded_rectangle([104, 578, 104 + int(760 * p), 614], radius=8, fill=CRIMSON)

    p2 = ease_out_quart((t - 0.5) / 1.4)
    d.rounded_rectangle([1004, 200, W - 64, 650], radius=18, fill=(16, 28, 48), outline=CYAN, width=3)
    d.text((1044, 228), "2025 年｜散戶警戒上升，轉向精準大案", font=f_yr, fill=CYAN)
    v25 = 8385 * p2
    d.text((1044, 300), "$" + format(int(v25), ",") + " 萬", font=f_big, fill=CYAN)
    d.text((1044, 412), "受害地址：" + format(int(106106 * p2), ",") + " 個（年減 -68%）", font=f_sub, fill=WHITE)
    d.text((1044, 464), "單筆最高釣魚：$650 萬美元（不含 Bybit 盲簽）", font=f_sub, fill=GOLD)
    d.text((1044, 516), "但 2025/02 Bybit 單一盲簽案就高達 $15 億！", font=f_sub, fill=(255, 160, 170))
    d.rounded_rectangle([1044, 578, 1044 + max(16, int(760 * (83.85 / 494.0) * p2)), 614], radius=8, fill=CYAN)

    p3 = ease_out_cubic((t - 1.3) / 0.8)
    if p3 > 0.05:
        d.rounded_rectangle([64, 694, W - 64, 830], radius=16, fill=CARD_BG, outline=GOLD, width=2)
        d.text((104, 718), "核心警訊：釣魚總額下滑，不代表駭客收手！", font=f_note, fill=GOLD)
        d.text((104, 766), "駭客正從廣撒網轉為針對冷錢包與大戶的「盲簽前端劫持＋社交工程」，一次得手就是千萬到上億美元。", font=f_sub, fill=WHITE)

    return _ambient_motion(img, t, dur)


def render_cw_signature_types_frame(t: float, dur: float, fb: str, fr: str) -> Image.Image:
    """3-card animated breakdown of Permit, setApprovalForAll, and Blind Signing."""
    img, d = _base_canvas(
        "MALICIOUS SIGNATURES｜三種最致命的惡意簽名",
        "沒有輸入私鑰，幣怎麼被轉走的？看懂這 3 種簽名陷阱",
        "簽名即授權",
        fb,
        fr,
    )
    cards = [
        (
            "01｜Permit (EIP-2612)",
            "離線免 Gas 簽名",
            CRIMSON,
            [
                "• 看起來像「登入驗證」，完全不收手續費",
                "• 實質是把代幣的無限額動用權簽給駭客",
                "• 駭客拿到簽名後自行上鏈，秒抽 USDT/USDC",
            ],
            "防線：看到 spender / value / deadline 立刻拒絕",
        ),
        (
            "02｜setApprovalForAll",
            "整批資產無限授權",
            GOLD,
            [
                "• 常見於假空投、假質押、假 NFT 鑄造頁",
                "• 一次簽名就把整類資產的全部控制權交出",
                "• 就算幾個月後才發動，照樣把新進的幣轉走",
            ],
            "防線：定期到 Revoke.cash 檢查並撤銷舊授權",
        ),
        (
            "03｜Blind Signing 盲簽",
            "冷錢包螢幕只顯示亂碼",
            CYAN,
            [
                "• 2025/02 Bybit $15 億冷錢包失竊主因",
                "• 網頁顯示「正常轉帳」，硬體螢幕卻是一串雜湊",
                "• 操作員相信網頁畫面按下確認，等同交出金庫",
            ],
            "防線：關閉盲簽或只用支援 Clear Signing 的環境",
        ),
    ]
    f_t = _font(fb, 34)
    f_sub = _font(fb, 26)
    f_b = _font(fr, 25)
    f_def = _font(fb, 24)

    for i, (title, sub, col, bullets, defense) in enumerate(cards):
        p = ease_out_quart((t - i * 0.45) / 0.9)
        if p <= 0.01:
            continue
        cx = 64 + i * 608
        cy = int(204 + (1.0 - p) * 44)
        d.rounded_rectangle([cx, cy, cx + 576, cy + 626], radius=18, fill=CARD_BG, outline=col, width=3)
        d.text((cx + 28, cy + 28), title, font=f_t, fill=col)
        d.text((cx + 28, cy + 78), sub, font=f_sub, fill=WHITE)
        d.line([(cx + 28, cy + 124), (cx + 548, cy + 124)], fill=(50, 66, 100), width=2)
        for bi, btxt in enumerate(bullets):
            by = cy + 156 + bi * 108
            if len(btxt) > 20:
                d.text((cx + 28, by), btxt[:20], font=f_b, fill=WHITE)
                d.text((cx + 48, by + 38), btxt[20:], font=f_b, fill=MUTED)
            else:
                d.text((cx + 28, by), btxt, font=f_b, fill=WHITE)
        d.rounded_rectangle([cx + 24, cy + 506, cx + 552, cy + 600], radius=12, fill=(14, 34, 42), outline=EMERALD, width=2)
        if len(defense) > 20:
            d.text((cx + 40, cy + 520), defense[:20], font=f_def, fill=EMERALD)
            d.text((cx + 40, cy + 556), defense[20:], font=f_def, fill=WHITE)
        else:
            d.text((cx + 40, cy + 536), defense, font=f_def, fill=EMERALD)

    return _ambient_motion(img, t, dur)


def render_cw_supply_chain_timeline_frame(t: float, dur: float, fb: str, fr: str) -> Image.Image:
    """4-node animated 2025-2026 fake-seed & hardware supply-chain attack timeline."""
    img, d = _base_canvas(
        "SUPPLY CHAIN & SEED PHISHING｜2025–2026 真實時間線",
        "從紙本詐騙信到授權經銷商硬體植入：助記詞怎麼從源頭外洩？",
        "最新 2026 案例",
        fb,
        fr,
    )
    nodes = [
        ("2025/04", "假官方實體信件", "寄到用戶真實住家，附 QR Code 騙輸入 24 個助記詞", GOLD),
        ("2026/01", "$2.82 億社交工程", "冒充客服騙過硬體錢包大戶，單筆搬空 BTC 與 LTC", (255, 118, 66)),
        ("2026/04", "App Store 假 App", "蘋果官方商店混入假 Ledger Live，數日捲走 $950 萬", CYAN),
        ("2026/10", "經銷商硬體植入", "授權經銷商 CryptoBilis 設備遭偷裝晶片，失竊 $9,100 萬+", CRIMSON),
    ]
    rail_p = ease_out_cubic(t / 1.8)
    d.line([(120, 360), (120 + int(1680 * rail_p), 360)], fill=CRIMSON, width=6)

    f_date = _font(fb, 34)
    f_t = _font(fb, 30)
    f_b = _font(fr, 24)

    for i, (dt, title, desc, col) in enumerate(nodes):
        pn = ease_out_quart((t - i * 0.5) / 0.85)
        if pn <= 0.01:
            continue
        nx = 120 + i * 440
        d.ellipse([nx - 18, 342, nx + 18, 378], fill=col, outline=WHITE, width=3)
        d.text((nx - 20, 286), dt, font=f_date, fill=col)

        cy = int(414 + (1.0 - pn) * 36)
        d.rounded_rectangle([nx - 36, cy, nx + 368, cy + 380], radius=16, fill=CARD_BG, outline=col, width=3)
        d.text((nx - 12, cy + 28), title, font=f_t, fill=WHITE)
        d.line([(nx - 12, cy + 82), (nx + 344, cy + 82)], fill=(48, 64, 98), width=2)
        lines = [desc[k : k + 14] for k in range(0, len(desc), 14)]
        for li, ln in enumerate(lines):
            d.text((nx - 12, cy + 108 + li * 44), ln, font=f_b, fill=MUTED if li > 0 else WHITE)

    return _ambient_motion(img, t, dur)


def render_cw_five_defenses_frame(t: float, dur: float, fb: str, fr: str) -> Image.Image:
    """Silky 30fps 5-point Cold Wallet Defense Checklist."""
    img, d = _base_canvas(
        "ACTIONABLE CHECKLIST｜冷錢包 5 道鐵壁防線",
        "現在就能做到的 5 個防駭習慣，擋下這 3 種盜幣手法",
        "建議截圖收藏",
        fb,
        fr,
    )
    items = [
        ("01", "只從品牌官網直購，開機後自己重置生成新助記詞", "拒絕二手、拍賣與任何預先印好或刮刮卡助記詞，買來先測一次還原再轉大額"),
        ("02", "絕不從「交易紀錄」複製地址，只用白名單地址簿", "轉帳前完整核對頭 6 碼＋中間隨機 6 碼＋尾 6 碼，大額務必先轉小額測試"),
        ("03", "三層錢包隔離：熱錢包當零錢包、冷錢包只存不互動", "冷錢包永遠不連 DeFi、不領空投、不簽 Permit，互動一律用獨立小額熱錢包"),
        ("04", "關閉盲簽（Blind Signing）＋定期上 Revoke.cash 清授權", "螢幕看不懂的交易一律拒簽；若冷錢包曾連過外部網站，立刻檢查並撤銷舊授權"),
        ("05", "24 個助記詞永不拍照、不進雲端、不輸進任何 App 或網站", "官方永遠不會寄信、打電話或彈視窗跟你要助記詞；大額資產加上 Passphrase（第 25 詞）"),
    ]
    f_num = _font(fb, 34)
    f_t = _font(fb, 30)
    f_b = _font(fr, 24)

    for i, (num, title, desc) in enumerate(items):
        p = ease_out_quart((t - i * 0.42) / 0.8)
        if p <= 0.01:
            continue
        ry = 186 + i * 134
        rx = int(64 + (1.0 - p) * 48)
        d.rounded_rectangle([rx, ry, W - 64, ry + 114], radius=14, fill=CARD_BG, outline=EMERALD if p > 0.7 else CARD_BORDER, width=2)
        d.rounded_rectangle([rx + 20, ry + 22, rx + 96, ry + 92], radius=12, fill=(16, 56, 48), outline=EMERALD, width=2)
        d.text((rx + 36, ry + 34), num, font=f_num, fill=EMERALD)
        d.text((rx + 120, ry + 18), title, font=f_t, fill=WHITE)
        d.text((rx + 120, ry + 64), desc, font=f_b, fill=MUTED)

    return _ambient_motion(img, t, dur)


def render_cw_laomo_desk_frame(
    laomo_frame_rgb: np.ndarray,
    t: float,
    dur: float,
    kicker: str,
    headline: str,
    kpi_val: float,
    kpi_prefix: str,
    kpi_unit: str,
    kpi_caption: str,
    bullets: list[str],
    fb: str,
    fr: str,
) -> Image.Image:
    """Upgraded Laomo Forensics Desk v2: true-30fps MCI Laomo clip on left + crisp stepped TV data card on right."""
    canvas = Image.new("RGB", (W, H), (8, 12, 22))
    lh, lw = laomo_frame_rgb.shape[:2]
    src_im = Image.fromarray(laomo_frame_rgb, "RGB")
    new_w = int(round(lw * (H / lh)))
    resized = src_im.resize((new_w, H), Image.Resampling.BILINEAR)
    crop_x = max(0, (new_w - 1020) // 2 - 40)
    left_panel = resized.crop((crop_x, 0, crop_x + 1020, H))
    canvas.paste(left_panel, (0, 0))

    arr = np.asarray(canvas, dtype=np.float32)
    blend_x0, blend_x1 = 860, 1020
    alpha = np.linspace(0.0, 1.0, blend_x1 - blend_x0, dtype=np.float32)[None, :, None]
    desk_col = np.array([10.0, 15.0, 28.0], dtype=np.float32)[None, None, :]
    arr[:, blend_x0:blend_x1] = arr[:, blend_x0:blend_x1] * (1.0 - alpha) + desk_col * alpha
    arr[:, blend_x1:] = desk_col
    bot_h = 200
    b_grad = np.linspace(1.0, 0.35, bot_h, dtype=np.float32)[:, None, None]
    arr[H - bot_h :] *= b_grad
    canvas = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")

    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, W, 6], fill=GOLD)

    f_tag = _font(fb, 24)
    d.rounded_rectangle([42, 28, 390, 72], radius=10, fill=(24, 28, 44), outline=GOLD, width=2)
    d.text((60, 35), "老莫分析 // ON-CHAIN DESK", font=f_tag, fill=GOLD)

    tx0, ty0, tx1, ty1 = 960, 68, 1864, 838
    d.rounded_rectangle([tx0 - 6, ty0 - 6, tx1 + 6, ty1 + 6], radius=22, fill=(22, 30, 48), outline=(72, 88, 124), width=3)
    d.rounded_rectangle([tx0, ty0, tx1, ty1], radius=18, fill=(13, 19, 34), outline=CYAN, width=2)

    d.rounded_rectangle([tx0 + 24, ty0 + 22, tx1 - 24, ty0 + 74], radius=10, fill=(20, 32, 56))
    f_th = _font(fb, 24)
    d.text((tx0 + 42, ty0 + 34), kicker, font=f_th, fill=CYAN)
    d.ellipse([tx1 - 196, ty0 + 40, tx1 - 180, ty0 + 56], fill=CRIMSON if int(t*2)%2==0 else (120,30,44))
    d.text((tx1 - 170, ty0 + 34), "DATA LIVE", font=f_th, fill=(255, 180, 188))

    f_hl = _font(fb, 36)
    d.text((tx0 + 32, ty0 + 96), headline, font=f_hl, fill=WHITE)
    d.line([(tx0 + 32, ty0 + 152), (tx1 - 32, ty0 + 152)], fill=(44, 60, 94), width=2)

    pk = ease_out_quart(t / 1.2)
    cur_val = kpi_val * pk
    if abs(kpi_val - round(kpi_val)) < 1e-6:
        val_txt = kpi_prefix + format(int(round(cur_val)), ",") + kpi_unit
    else:
        val_txt = kpi_prefix + ("%.2f" % cur_val) + kpi_unit
    f_kpi = _font(fb, 86)
    f_cap = _font(fr, 27)
    d.text((tx0 + 34, ty0 + 174), val_txt, font=f_kpi, fill=GOLD)
    d.text((tx0 + 36, ty0 + 286), kpi_caption, font=f_cap, fill=MUTED)

    f_bul = _font(fb, 27)
    for bi, btxt in enumerate(bullets[:3]):
        pb = ease_out_quart((t - 0.7 - bi * 0.65) / 0.75)
        if pb <= 0.02:
            continue
        by = int(ty0 + 356 + bi * 124 + (1.0 - pb) * 20)
        d.rounded_rectangle([tx0 + 32, by, tx1 - 32, by + 104], radius=12, fill=(20, 30, 52), outline=(56, 78, 118), width=2)
        d.rounded_rectangle([tx0 + 32, by, tx0 + 44, by + 104], radius=4, fill=EMERALD if bi == 2 else CYAN)
        if len(btxt) > 25:
            d.text((tx0 + 62, by + 14), btxt[:25], font=f_bul, fill=WHITE)
            d.text((tx0 + 62, by + 54), btxt[25:], font=f_bul, fill=(200, 214, 238))
        else:
            d.text((tx0 + 62, by + 32), btxt, font=f_bul, fill=WHITE)

    return _ambient_motion(canvas, t, dur)
