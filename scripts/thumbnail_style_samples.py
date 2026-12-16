"""縮圖風格升級小樣（競品手法學形不學誇大）。

三種構圖，全部程式繪製、GitHub 可重現：
  A 大數字＋情緒詞＋訊號對照（估值底部 vs 趨勢下行）
  B 老莫結論＋問號雙向箭頭（分歧盤整，不暗示無依據方向）
  C 貓表情＋衝突數字

數據必須是查證過的真實值（見 docs/CHANNEL_GROWTH_RULES.md 第 2 節
「競品縮圖手法」規則）：箭頭方向須有老莫訊號表依據，分歧盤整
只准問號／雙向箭頭。範例數據為 2026-12-16 老莫訊號表實測值。

用法：python3 scripts/thumbnail_style_samples.py [輸出目錄]
老莫幀需先從 assets/laomo/clips/explain-grey.mp4 抽幀，或以
--laomo-frame 指定；缺幀時 B 版改用深色底＋大問號（不造假人物）。
"""

import os
import sys

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 2026-12-16 老莫訊號表實測（查證值，勿改成示意數字）
DATA = {
    "loss_pct": "61.6%",        # 供應虧損比例（BGeometrics）
    "mvrv": "0.875",            # MVRV（CoinMetrics）
    "fear_greed": "6",          # 恐懼貪婪指數（alternative.me）
    "conclusion": "分歧盤整",    # 老莫結論，信心低
    "chain_score": 1.03,        # 鏈上估值類別分數
    "price_score": -0.67,       # 價格/技術類別分數
}

YELLOW = (255, 214, 0)
GREEN = (57, 255, 20)
RED = (255, 59, 48)
WHITE = (255, 255, 255)
BLACK = (8, 10, 16)
PANEL = (18, 22, 34)
GREY = (150, 160, 180)


def font(size):
    return ImageFont.truetype(FONT, size)


def text(d, xy, s, size, fill, stroke=0, anchor="la"):
    d.text(xy, s, font=font(size), fill=fill, anchor=anchor,
           stroke_width=stroke, stroke_fill=(0, 0, 0))


def arrow(d, x0, y0, x1, y1, color, width=26):
    """粗箭頭（競品大箭頭手法；方向須有訊號依據）。"""
    import math
    d.line([(x0, y0), (x1, y1)], fill=color, width=width)
    ang = math.atan2(y1 - y0, x1 - x0)
    for da in (2.65, -2.65):
        hx = x1 + 78 * math.cos(ang + da)
        hy = y1 + 78 * math.sin(ang + da)
        d.line([(x1, y1), (hx, hy)], fill=color, width=width)


def sample_a():
    """A：大數字＋情緒詞＋訊號對照。"""
    img = Image.new("RGB", (W, H), BLACK)
    d = ImageDraw.Draw(img)
    # 頂部大數字＋情緒詞（競品「200億刀 太瘋狂」結構，數字查證）
    text(d, (36, 18), DATA["loss_pct"], 150, YELLOW, stroke=4)
    text(d, (560, 52), "在虧損", 104, WHITE, stroke=4)
    d.rounded_rectangle([916, 34, 1244, 168], 14, fill=(70, 76, 88))
    text(d, (1080, 48), "太恐慌", 96, GREEN, stroke=3, anchor="ma")
    # 訊號對照兩格：估值底部條件 vs 趨勢仍下行（真實類別分數）
    for i, (title, val, color, note) in enumerate([
        ("估值：底部區", f"MVRV {DATA['mvrv']}", GREEN, "歷史底部條件"),
        ("趨勢：還下行", "跌破200週線", RED, "價格結構偏空"),
    ]):
        x = 36 + i * 624
        d.rounded_rectangle([x, 216, x + 588, 545], 16, fill=PANEL,
                            outline=(60, 70, 95), width=3)
        text(d, (x + 294, 240), title, 62, WHITE, anchor="ma")
        text(d, (x + 294, 330), val, 84, color, stroke=3, anchor="ma")
        # 分數條（-2..+2 真實類別分數）
        score = DATA["chain_score"] if i == 0 else DATA["price_score"]
        bx0, bx1, by = x + 64, x + 524, 478
        d.line([(bx0, by), (bx1, by)], fill=GREY, width=6)
        mid = (bx0 + bx1) // 2
        end = int(mid + score / 2 * (bx1 - bx0) / 2)
        d.line([(mid, by), (end, by)], fill=color, width=22)
        text(d, (x + 294, 500), note, 40, GREY, anchor="ma")
    # 新手友善示範：MVRV 值必帶判讀範圍條（區間＋當前位置＋白話）
    from media.indicator_ranges import draw_range_bar
    d.rounded_rectangle([36, 560, 1244, 700], 14, fill=(10, 16, 32))
    draw_range_bar(img, (64, 572, 1216, 694), "mvrv", 0.875,
                   title_size=36, label_size=28)
    # 底部疑問（片中回答，不標題黨）
    text(d, (640, 548), "底部到了，還是還沒跌完？", 44, YELLOW,
         stroke=3, anchor="ma")
    return img


def sample_b(laomo_frame=None):
    """B：老莫結論＋問號雙向箭頭（分歧盤整不暗示方向）。"""
    img = Image.new("RGB", (W, H), BLACK)
    if laomo_frame and os.path.isfile(laomo_frame):
        frame = Image.open(laomo_frame).convert("RGB")
        # 裁老莫本人（左半）放大置右
        crop = frame.crop((60, 0, 640, frame.height)).resize((620, H))
        img.paste(crop, (W - 620, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 700, H], fill=BLACK)
    text(d, (36, 30), "老莫判斷", 56, GREY)
    text(d, (30, 100), DATA["conclusion"], 138, WHITE, stroke=5)
    text(d, (36, 272), f"{DATA['loss_pct']} 虧損", 92, YELLOW, stroke=4)
    text(d, (36, 384), f"恐懼貪婪 {DATA['fear_greed']}", 92, RED, stroke=4)
    # 雙向箭頭＋問號：訊號分歧，方向未定（有訊號表依據才准單向）
    arrow(d, 60, 660, 290, 545, GREEN, width=34)
    arrow(d, 600, 545, 370, 660, RED, width=34)
    text(d, (330, 505), "?", 150, YELLOW, stroke=6, anchor="ma")
    return img


def sample_c():
    """C：貓表情＋衝突數字（表情跟題材情緒走、輪替）。"""
    img = Image.new("RGB", (W, H), (10, 16, 36))
    cat_path = os.path.join(ROOT, "assets/thumb_expressions/shocked.jpg")
    if os.path.isfile(cat_path):
        cat = Image.open(cat_path).convert("RGB").resize((600, 600))
        img.paste(cat, (W - 600, 60))
    d = ImageDraw.Draw(img)
    text(d, (36, 36), "恐懼貪婪", 88, WHITE, stroke=4)
    text(d, (30, 140), DATA["fear_greed"], 300, RED, stroke=8)
    d.rounded_rectangle([36, 480, 620, 612], 16, fill=YELLOW)
    text(d, (328, 498), f"{DATA['loss_pct']} 在虧損", 76, BLACK,
         anchor="ma")
    text(d, (36, 628), "全市場投降了？", 62, GREEN, stroke=4)
    return img


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    laomo = None
    if "--laomo-frame" in sys.argv:
        laomo = sys.argv[sys.argv.index("--laomo-frame") + 1]
    os.makedirs(out, exist_ok=True)
    for name, img in [
        ("thumb-style-A-bignum-emotion-contrast.png", sample_a()),
        ("thumb-style-B-laomo-question-arrow.png", sample_b(laomo)),
        ("thumb-style-C-cat-conflict-number.png", sample_c()),
    ]:
        path = os.path.join(out, name)
        img.save(path)
        print(path, img.size)


if __name__ == "__main__":
    main()
