"""主影片縮圖標題排版與衝擊式縮圖繪製。"""

import os
import re
def split_thumb_title(text, font, draw, max_width, max_lines=3):
    text = re.sub(r'\s+', '', text).strip()
    if not text:
        return []

    preferred_breaks = ('！', '？', '：', '｜', '，', '、')
    lines = []
    current = ''
    for char in text:
        trial = current + char
        if draw.textbbox((0, 0), trial, font=font)[2] <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = char
        if len(current) >= 11 and char in preferred_breaks:
            lines.append(current)
            current = ''
        elif len(current) >= 12:
            lines.append(current)
            current = ''

    if current:
        lines.append(current)

    return lines


def _cjk_chars(text):
    return "".join(ch for ch in str(text or "") if "\u4e00" <= ch <= "\u9fff")


def _fit_cjk_hook(text, fallback):
    compact = _cjk_chars(text)
    if 6 <= len(compact) <= 9:
        return compact
    if len(compact) > 9:
        return compact[:9]
    return fallback


def _daily_thumb_hook(mdata, sdata):
    fng = mdata.get("fng_num")
    pct = mdata.get("btc_pct")
    if fng is not None and int(fng) <= 40:
        return f"恐慌指數{int(fng)}守得住"
    if pct is not None and float(pct) <= -3:
        return "比特幣急跌了"
    if pct is not None and float(pct) >= 3:
        return "比特幣急漲了"
    raw = re.sub(r"^【幣看趨勢】|\([^)]+\)$", "", str(sdata.get("video_title") or ""))
    for part in re.split(r"[，。！？、\s｜|]+", raw):
        hook = _fit_cjk_hook(part, "")
        if hook:
            return hook
    return "比特幣守得住"


def _draw_impact_thumb(image, hook, badges, avatar_box, get_system_font_path):
    from PIL import Image, ImageDraw, ImageFont

    draw = ImageDraw.Draw(image)
    width, height = image.size
    draw.rectangle((0, 0, width, height), fill="#070b14")
    draw.rectangle((0, 0, int(width * 0.035), height), fill="#f59e0b")
    font_path = get_system_font_path()
    text_x = int(width * 0.07)
    text_y = int(height * 0.22)
    # Reserve a hard exclusion zone for the avatar. The previous fixed 62%-width
    # title area extended underneath avatars starting at 66.7%, hiding the last glyph.
    if avatar_box:
        max_text_width = max(1, int(avatar_box[0]) - text_x - max(24, int(width * 0.018)))
    else:
        max_text_width = max(1, width - text_x - int(width * 0.06))
    hook_font = ImageFont.truetype(font_path, 72)
    for size in range(int(height * 0.22), 35, -2):
        candidate = ImageFont.truetype(font_path, size)
        stroke = max(4, candidate.size // 12)
        bbox = draw.textbbox((0, 0), hook, font=candidate, stroke_width=stroke)
        if bbox[2] - bbox[0] <= max_text_width:
            hook_font = candidate
            break
    stroke_width = max(4, hook_font.size // 12)
    # Final defensive fit includes the actual outline width, not only glyph width.
    bbox = draw.textbbox((0, 0), hook, font=hook_font, stroke_width=stroke_width)
    while bbox[2] - bbox[0] > max_text_width and hook_font.size > 34:
        hook_font = ImageFont.truetype(font_path, hook_font.size - 2)
        stroke_width = max(4, hook_font.size // 12)
        bbox = draw.textbbox((0, 0), hook, font=hook_font, stroke_width=stroke_width)
    draw.text((text_x + 8, text_y + 8), hook, font=hook_font, fill="#000000", stroke_width=stroke_width)
    draw.text(
        (text_x, text_y), hook, font=hook_font, fill="#fff7ed",
        stroke_width=stroke_width, stroke_fill="#000000",
    )
    badge_font = ImageFont.truetype(font_path, max(28, int(height * 0.055)))
    badge_x = int(width * 0.68)
    badge_y = int(height * 0.62)
    for label, fill in badges:
        draw.rounded_rectangle(
            (badge_x, badge_y, width - int(width * 0.04), badge_y + int(height * 0.12)),
            radius=18, fill=fill,
        )
        draw.text(
            (badge_x + 24, badge_y + int(height * 0.025)),
            label, font=badge_font, fill="#ffffff",
        )
        badge_y += int(height * 0.15)
    if avatar_box and os.path.exists("avatar.png"):
        left, top, box_w, box_h = avatar_box
        with Image.open("avatar.png") as avatar:
            avatar = avatar.convert("RGBA").resize((box_w, box_h), Image.LANCZOS)
            image.paste(avatar, (left, top), avatar)
        draw.rounded_rectangle(
            (left - 8, top - 8, left + box_w + 8, top + box_h + 8),
            radius=28, outline="#f59e0b", width=8,
        )



def write_tutorial_thumb(tutorial, *, presentation, get_system_font_path):
    from PIL import Image
    title = presentation.strip_bracket_tags(
        tutorial.get("title") or tutorial.get("lesson_title") or "成本帶怎麼看"
    )
    hook = _fit_cjk_hook(title, "成本帶怎麼看")
    image = Image.new("RGB", (1280, 720), "#070b14")
    _draw_impact_thumb(
        image, hook,
        [(str(tutorial.get("ep_id") or "深潛"), "#d97706")],
        (860, 36, 360, 360) if os.path.exists("avatar.png") else None,
    )
    image.save("thumb_tutorial.jpg", "JPEG", quality=92)
    return "thumb_tutorial.jpg"
