#!/usr/bin/env python3
"""Thumbnail for 防詐騙宣導 first episode (v2)."""
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from pathlib import Path

REPO = Path("/workspace/anti_scam_ep01_worktree")
A = Path("/workspace/anti_scam_ep01/assets/screens")
OUT = Path("/workspace/anti_scam_ep01/out")
FB = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

def font(sz):
    return ImageFont.truetype(FB, sz, index=0)

def circle(path, size):
    im = Image.open(path).convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    return out

def rmask(size, r):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0]-1, size[1]-1], radius=r, fill=255)
    return m

W, H = 1280, 720
bg = Image.new("RGB", (W, H), (8, 12, 28))
glow = Image.new("RGB", (W, H), (8, 12, 28))
gd = ImageDraw.Draw(glow)
gd.ellipse([720, -160, 1460, 820], fill=(130, 22, 32))
glow = glow.filter(ImageFilter.GaussianBlur(130))
bg = Image.blend(bg, glow, 0.6)
d = ImageDraw.Draw(bg)

pill = "防詐騙宣導"
fp = font(34)
tb = d.textbbox((0, 0), pill, font=fp)
d.rounded_rectangle([52, 38, 52 + tb[2]-tb[0] + 44, 96], radius=16, fill=(250, 204, 21))
d.text((74, 46), pill, font=fp, fill=(15, 23, 42))

f1 = font(86)
d.text((52, 124), "蝦皮盜刷", font=f1, fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0))
x = 52 + d.textlength("蝦皮盜刷", font=f1)
d.text((x + 6, 124), "10萬5千？", font=f1, fill=(248, 113, 113), stroke_width=4, stroke_fill=(0, 0, 0))

d.text((52, 236), "Apple 高額訂閱通知", font=font(66), fill=(255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0))

f3 = font(74)
d.text((52, 330), "先別點！", font=f3, fill=(250, 204, 21), stroke_width=4, stroke_fill=(0, 0, 0))
x3 = 52 + d.textlength("先別點！", font=f3)
d.text((x3 + 8, 338), "4步驟看穿", font=font(62), fill=(125, 211, 252), stroke_width=3, stroke_fill=(0, 0, 0))

cat = circle(REPO / "cat_single.png", 146)
dog = circle(REPO / "dog_single.png", 146)
bg.paste(cat, (52, 522), cat)
bg.paste(dog, (182, 522), dog)
d = ImageDraw.Draw(bg)
d.ellipse([52, 522, 198, 668], outline=(125, 211, 252), width=5)
d.ellipse([182, 522, 328, 668], outline=(250, 204, 21), width=5)
d.text((352, 546), "以太喵 × 比特汪", font=font(38), fill=(255, 255, 255))
d.text((352, 602), "誤踩了？止血 SOP 一次看懂", font=font(31), fill=(250, 204, 21))

# Real user screenshot, cropped tight to the scam bubble so the text is legible
shot = Image.open(A / "user_shopee_imessage_1.png").convert("RGB")
cx0, cy0, cx1, cy1 = 40, 300, 880, 2110
crop = shot.crop((cx0, cy0, cx1, cy1))
target_h = 676
scale = target_h / crop.height
tw = int(crop.width * scale)
crop = crop.resize((tw, target_h), Image.Resampling.LANCZOS)
crop = ImageEnhance.Contrast(crop).enhance(1.1)
crop = ImageEnhance.Brightness(crop).enhance(1.12)
px = W - tw - 40
py = 24
sh = Image.new("RGBA", (tw + 80, target_h + 80), (0, 0, 0, 0))
ImageDraw.Draw(sh).rounded_rectangle([40, 40, tw + 40, target_h + 40], radius=30, fill=(0, 0, 0, 200))
sh = sh.filter(ImageFilter.GaussianBlur(20))
bg.paste(sh, (px - 40, py - 26), sh)
bg.paste(crop, (px, py), rmask((tw, target_h), 28))
d = ImageDraw.Draw(bg)
d.rounded_rectangle([px, py, px + tw - 1, py + target_h - 1], radius=28, outline=(248, 113, 113), width=6)

def box(x0, y0, x1, y1):
    sx = px + (x0 - cx0) * scale
    sy = py + (y0 - cy0) * scale
    ex = px + (x1 - cx0) * scale
    ey = py + (y1 - cy0) * scale
    d.rounded_rectangle([sx, sy, ex, ey], radius=8, outline=(255, 59, 48), width=6)

# deadline block and amount lines, in original screenshot coordinates
box(66, 500, 842, 905)
box(66, 1862, 846, 2052)

# label tag removed
if False:
    tag = "真實詐騙截圖"
    ft = font(30)
    tt = d.textbbox((0, 0), tag, font=ft)
    twd = tt[2]-tt[0] + 36
    lx = px + (tw - twd)//2
    d.rounded_rectangle([lx, py - 4, lx + twd, py + 44], radius=12, fill=(220, 38, 38))
    d.text((lx + 18, py + 2), tag, font=ft, fill=(255, 255, 255))

bg.save(OUT / "anti_scam_01_thumbnail.png")
bg.save(OUT / "anti_scam_01_thumbnail.jpg", quality=92)
print("saved", "tw", tw, "px", px, "scale", scale)
