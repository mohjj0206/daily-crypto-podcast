#!/usr/bin/env python3
"""Generate a 1280x720 YouTube thumbnail with PIL.

Style (channel lock): deep-navy background, big high-contrast title on the
left, the verified number in large yellow type under it, and the hosts
(以太喵 cat.png / 比特汪 dog.png from ../public) large on the right.

Usage:
    python3 make_thumbnail.py --title "ETF進2.817億，誰在賣？" \
        --number '$50,705' --date 2026-12-26 \
        --series '幣圈報報・每日晨報' --out /tmp/thumb.jpg

The number is packaging, so it must be a verified figure the narration
actually states; thumbnail_check.py enforces that against the timeline.
Font: $THUMB_FONT if set, else the first CJK bold font found on the system.
"""
import argparse
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
NAVY_TOP = (8, 24, 58)
NAVY_BOTTOM = (4, 12, 34)
WHITE = (255, 255, 255)
YELLOW = (255, 209, 0)
ACCENT = (255, 92, 92)
MUTED = (170, 195, 235)
TEXT_X = 56
TEXT_W = 740  # left column; hosts own the right ~440px

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKtc-Bold.otf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
PUBLIC_DIR = Path(__file__).resolve().parent.parent / "public"


def find_font_path() -> str | None:
    env = os.environ.get("THUMB_FONT")
    if env and Path(env).is_file():
        return env
    for cand in FONT_CANDIDATES:
        if Path(cand).is_file():
            return cand
    return None


FONT_PATH = find_font_path()


def font(size: int) -> ImageFont.FreeTypeFont:
    if FONT_PATH is None:
        print("WARN no CJK font found; set THUMB_FONT (text may not render)",
              file=sys.stderr)
        return ImageFont.load_default()
    return ImageFont.truetype(FONT_PATH, size)


def text_w(draw: ImageDraw.ImageDraw, text: str, fnt) -> float:
    return draw.textlength(text, font=fnt)


def wrap(draw, text: str, fnt, max_w: int) -> list[str]:
    """Greedy wrap; CJK has no spaces so wrap per character, keep latin
    words/numbers intact where possible."""
    lines, cur = [], ""
    for ch in text:
        trial = cur + ch
        # closing punctuation never starts a line; let it overflow slightly
        if cur and ch not in "，。？！、；：）」』%…" \
                and text_w(draw, trial, fnt) > max_w:
            lines.append(cur)
            cur = ch.lstrip()
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def fit_title(draw, title: str, max_lines: int = 3):
    for size in range(104, 47, -4):
        fnt = font(size)
        lines = wrap(draw, title, fnt, TEXT_W)
        if len(lines) <= max_lines:
            return fnt, lines
    fnt = font(48)
    return fnt, wrap(draw, title, fnt, TEXT_W)[:max_lines]


def fit_single_line(draw, text: str, start: int, max_w: int):
    size = start
    while size > 32 and text_w(draw, text, font(size)) > max_w:
        size -= 4
    return font(size)


def paste_host(canvas: Image.Image, path: Path, box_w: int,
               center_x: int, bottom: int) -> bool:
    if not path.is_file():
        print(f"WARN host image missing: {path}", file=sys.stderr)
        return False
    im = Image.open(path).convert("RGBA")
    bbox = im.getchannel("A").getbbox()
    if bbox:
        im = im.crop(bbox)
    scale = box_w / im.width
    im = im.resize((box_w, max(1, round(im.height * scale))),
                   Image.LANCZOS)
    canvas.alpha_composite(im, (round(center_x - im.width / 2),
                                bottom - im.height))
    return True


def make(title: str, number: str, date: str, series: str,
         out: Path) -> Path:
    img = Image.new("RGBA", (W, H), NAVY_BOTTOM + (255,))
    px = img.load()
    for y in range(H):  # vertical navy gradient
        t = y / (H - 1)
        row = tuple(round(NAVY_TOP[i] + (NAVY_BOTTOM[i] - NAVY_TOP[i]) * t)
                    for i in range(3)) + (255,)
        for x in range(W):
            px[x, y] = row
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 18, H], fill=ACCENT + (255,))  # left accent bar
    # soft disc behind the hosts so they pop off the navy
    draw.ellipse([800, 120, 1300, 620], fill=(20, 48, 105, 255))

    # series pill + date, top-left
    pill_font = font(36)
    pill_text = series
    pill_w = text_w(draw, pill_text, pill_font) + 44
    draw.rounded_rectangle([TEXT_X, 44, TEXT_X + pill_w, 108], radius=32,
                           fill=ACCENT + (255,))
    draw.text((TEXT_X + 22, 56), pill_text, font=pill_font, fill=WHITE)
    if date:
        draw.text((TEXT_X + pill_w + 24, 58), date, font=font(36),
                  fill=MUTED)

    # title, left, white with dark stroke for contrast at small sizes
    title_font, lines = fit_title(draw, title)
    line_h = round(title_font.size * 1.18)
    y = 150
    for line in lines:
        draw.text((TEXT_X, y), line, font=title_font, fill=WHITE,
                  stroke_width=3, stroke_fill=(0, 0, 0))
        y += line_h

    # the verified number, large yellow, under the title
    if number:
        num_font = fit_single_line(draw, number, 150, TEXT_W)
        draw.text((TEXT_X, y + 18), number, font=num_font, fill=YELLOW,
                  stroke_width=4, stroke_fill=(0, 0, 0))

    # hosts right: cat front-left, dog back-right, both large
    paste_host(img, PUBLIC_DIR / "dog.png", 330, 1120, 705)
    paste_host(img, PUBLIC_DIR / "cat.png", 370, 905, 715)

    out.parent.mkdir(parents=True, exist_ok=True)
    rgb = img.convert("RGB")
    if out.suffix.lower() in (".jpg", ".jpeg"):
        rgb.save(out, "JPEG", quality=90)
    else:
        rgb.save(out, "PNG")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--title", required=True, help="big left-hand title text")
    ap.add_argument("--number", default="",
                    help="verified number shown in large yellow type")
    ap.add_argument("--out", required=True, help="output .jpg/.png path")
    ap.add_argument("--date", default="", help="e.g. 2026-12-26")
    ap.add_argument("--series", default="幣圈報報・每日晨報")
    args = ap.parse_args()
    if not args.title.strip():
        print("ERROR --title must not be empty", file=sys.stderr)
        return 1
    out = make(args.title.strip(), args.number.strip(), args.date.strip(),
               args.series.strip(), Path(args.out))
    print(f"OK {out} 1280x720 {out.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
