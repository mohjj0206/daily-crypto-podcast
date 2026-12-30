"""紅框對位閘門（Mo 2026-12-30：紅框多次歪斜，說過的話不可信、只有程式碼可信）。

舊 validate_annotations 只驗宣告數字（線寬/徽章/面積/座標範圍），
座標歪了、框到空白、框線壓字，宣告數字全對也照樣過。本模組驗
真實圖片像素：
1. 框內必須有文字墨跡（框到空白=歪，擋下）；
2. 框線不得壓字：框邊界帶內的墨跡不得貼齊邊界（留白 >= MIN_PAD_PX，
   貼齊代表框切過文字或太貼，擋下）；
3. 墨跡覆蓋率合理（太低=框錯位/太大，太高=框太小切字）；
4. 產生每框放大裁切證據圖（zoom crop），交付附圖逐框核對。
墨跡定義：與框內背景主色差異大的像素（深字淺底或淺字深底皆可）。
"""
from __future__ import annotations
from pathlib import Path

MIN_PAD_PX = 2          # 墨跡距框邊最小留白
MIN_INK_RATIO = 0.01    # 框內墨跡下限
MAX_INK_RATIO = 0.65    # 框內墨跡上限
EDGE_BAND_PX = 2        # 邊界帶寬度


def _ink_mask(im):
    """回傳 (w,h,set of (x,y) ink)；背景主色取全圖最常見色。"""
    px = im.load(); w, h = im.size
    from collections import Counter
    bg = Counter(im.getdata()).most_common(1)[0][0]
    ink = set()
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y][:3]
            if abs(r-bg[0]) + abs(g-bg[1]) + abs(b-bg[2]) > 180:
                ink.add((x, y))
    return w, h, ink


def validate_red_box_alignment(image, boxes) -> list:
    """image: PIL Image（畫紅框前原圖）；boxes: [(x0,y0,x1,y1,label),...] 比例座標。"""
    errors = []
    im = image.convert("RGB"); w, h, ink = _ink_mask(im)
    for j, b in enumerate(boxes or [], 1):
        x0, y0, x1, y1 = [float(v) for v in b[:4]]
        label = str(b[4]) if len(b) > 4 else ""
        bx0, by0, bx1, by1 = int(w*x0), int(h*y0), int(w*x1), int(h*y1)
        area = max(1, (bx1-bx0) * (by1-by0))
        inside = [(x, y) for (x, y) in ink if bx0 <= x < bx1 and by0 <= y < by1]
        ratio = len(inside) / area
        if ratio < MIN_INK_RATIO:
            errors.append(f"紅框{j}「{label}」框內幾乎無文字墨跡({ratio:.1%})，框歪/框到空白擋下")
            continue
        if ratio > MAX_INK_RATIO:
            errors.append(f"紅框{j}「{label}」墨跡覆蓋{ratio:.0%}過高，框太小切字擋下")
        # 壓字檢查：墨跡貼齊任一邊界（距離 < MIN_PAD_PX）= 框線壓字/切字
        min_dx = min(min(x-bx0, bx1-1-x) for x, y in inside)
        min_dy = min(min(y-by0, by1-1-y) for x, y in inside)
        if min_dx < MIN_PAD_PX or min_dy < MIN_PAD_PX:
            errors.append(
                f"紅框{j}「{label}」墨跡貼齊框邊(左右{min_dx}px/上下{min_dy}px"
                f"<{MIN_PAD_PX}px)，框線壓字或切字，須外擴座標擋下")
    return errors


def write_zoom_evidence(image, boxes, out_path, zoom=3, pad_ratio=0.04):
    """每框放大裁切拼成證據圖，附框號；交付逐框親眼核對。"""
    from PIL import Image, ImageDraw
    im = image.convert("RGB"); w, h = im.size
    crops = []
    for j, b in enumerate(boxes or [], 1):
        x0, y0, x1, y1 = [float(v) for v in b[:4]]
        px, py = int(w*pad_ratio), int(h*pad_ratio)
        box = (max(0, int(w*x0)-px), max(0, int(h*y0)-py),
               min(w, int(w*x1)+px), min(h, int(h*y1)+py))
        crop = im.crop(box)
        crop = crop.resize((crop.width*zoom, crop.height*zoom), Image.NEAREST)
        d = ImageDraw.Draw(crop)
        # 框邊裁切時 pad 被截斷，須以實際裁切原點換算，否則證據圖紅框本身歪掉
        d.rectangle([(int(w*x0)-box[0])*zoom, (int(h*y0)-box[1])*zoom,
                     (int(w*x1)-box[0])*zoom, (int(h*y1)-box[1])*zoom],
                    outline=(230, 30, 40), width=3)
        d.text((6, 4), f"#{j} {b[4] if len(b) > 4 else ''}", fill=(230, 30, 40))
        crops.append(crop)
    if not crops:
        return None
    W = max(c.width for c in crops); H = sum(c.height for c in crops)
    sheet = Image.new("RGB", (W, H), (255, 255, 255)); y = 0
    for c in crops:
        sheet.paste(c, (0, y)); y += c.height
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return out_path
