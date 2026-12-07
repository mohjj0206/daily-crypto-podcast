"""主影片縮圖標題排版與衝擊式縮圖繪製。"""

import os
import re
def split_thumb_title(text, font, draw, max_width, max_lines=3):
    """Wrap the complete title by measured pixel width; never discard trailing text."""
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if not raw:
        return []
    lines, current = [], ""
    for char in raw:
        candidate = current + char
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
            lines.append(current)
            current = char
        else:
            current = candidate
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
    """Use this episode's editorial subject; market figures belong in fixed badges."""
    sdata = sdata if isinstance(sdata, dict) else {}
    slides = sdata.get("visual_slides")
    first_slide = slides[0] if isinstance(slides, list) and slides and isinstance(slides[0], dict) else {}
    candidates = (
        sdata.get("editorial_lead"),
        sdata.get("core_conflict"),
        sdata.get("topic_title"),
        sdata.get("video_title"),
        sdata.get("ai_title"),
        first_slide.get("title"),
    )
    for candidate in candidates:
        title = re.sub(r"^【幣看(?:趨勢|深潛)】\s*", "", str(candidate or "")).strip()
        title = re.sub(r"\s*\([^)]*\)\s*$", "", title).strip()
        title = re.sub(r"^[「『“‘'\" ]+|[」』”’'\" ]+$", "", title).strip()
        title = re.sub(r"\s+", " ", title)
        if title and len(title) >= 5:
            # Thumbnail copy is a hook, not a miniature video title. Keep it
            # short enough to read at mobile size; BTC/FNG/price stay in badges.
            compact = "".join(
                char for char in title
                if char.isalnum() or "\\u3400" <= char <= "\\u9fff"
            )
            if len(compact) > 16:
                compact = compact[:16]
            if len(compact) >= 5:
                return compact
    return "今天市場在怕什麼？"


def _draw_impact_thumb(image, hook, badges, avatar_box, get_system_font_path, background_path=None):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    import subprocess

    draw = ImageDraw.Draw(image)
    width, height = image.size
    draw.rectangle((0, 0, width, height), fill="#070b14")
    background_applied = False
    if background_path and os.path.isfile(str(background_path)):
        frame_path = "thumb_broll_frame.jpg"
        try:
            if str(background_path).lower().endswith((".mp4", ".mov", ".m4v", ".webm")):
                subprocess.run(
                    ["ffmpeg", "-y", "-ss", "1", "-i", str(background_path),
                     "-frames:v", "1", "-vf",
                     f"scale={int(width * .46)}:{height}:force_original_aspect_ratio=increase,"
                     f"crop={int(width * .46)}:{height}", frame_path],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=30,
                )
                image_source = frame_path
            else:
                image_source = str(background_path)
            with Image.open(image_source) as source:
                panel_width = int(width * .46)
                panel = ImageOps.fit(source.convert("RGB"), (panel_width, height), method=Image.Resampling.LANCZOS)
                image.paste(panel, (width - panel_width, 0))
            # Blend the photo edge into the title area and keep badges legible.
            shade = Image.new("RGBA", (panel_width, height), (4, 9, 18, 76))
            image.paste(shade, (width - panel_width, 0), shade)
            background_applied = True
        except Exception as error:
            print(f"[Thumbnail] Pixabay still frame unavailable; using branded background: {error}")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, int(width * 0.035), height), fill="#f59e0b")
    font_path = get_system_font_path()
    text_x = int(width * 0.07)
    text_y = int(height * 0.22)
    # Reserve a hard exclusion zone for the avatar. The previous fixed 62%-width
    # title area extended underneath avatars starting at 66.7%, hiding the last glyph.
    badge_x = int(width * 0.68)
    if background_applied:
        max_text_width = max(1, int(width * 0.49) - text_x)
    elif avatar_box:
        max_text_width = max(1, int(avatar_box[0]) - text_x - max(24, int(width * 0.018)))
    else:
        max_text_width = max(1, width - text_x - int(width * 0.06))
    # Reserve the right-side badge column so long headlines cannot be covered by badges.
    max_text_width = min(max_text_width, badge_x - text_x - max(24, int(width * 0.018)))
    max_lines = 3
    hook_font = ImageFont.truetype(font_path, 72)
    hook_lines, chosen = [str(hook or "").strip()], False
    for size in range(min(112, int(height * 0.19)), 29, -2):
        candidate = ImageFont.truetype(font_path, size)
        stroke = max(3, candidate.size // 13)
        lines = split_thumb_title(hook, candidate, draw, max_text_width, max_lines=max_lines)
        line_height = int(candidate.size * 1.22)
        total_height = line_height * max(1, len(lines))
        fits_width = all(
            draw.textbbox((0, 0), line, font=candidate, stroke_width=stroke)[2] <= max_text_width
            for line in lines
        )
        if lines and len(lines) <= max_lines and fits_width and total_height <= int(height * 0.48):
            hook_font, hook_lines, chosen = candidate, lines, True
            break
    if not chosen:
        hook_font = ImageFont.truetype(font_path, 30)
        hook_lines = split_thumb_title(hook, hook_font, draw, max_text_width, max_lines=max_lines)
    stroke_width = max(3, hook_font.size // 13)
    line_height = int(hook_font.size * 1.22)
    total_height = line_height * len(hook_lines)
    text_y = max(int(height * 0.12), int((height - total_height) * 0.43))
    for line in hook_lines:
        draw.text((text_x + 5, text_y + 5), line, font=hook_font, fill="#000000",
                  stroke_width=stroke_width, stroke_fill="#000000")
        draw.text((text_x, text_y), line, font=hook_font, fill="#fff7ed",
                  stroke_width=stroke_width, stroke_fill="#000000")
        text_y += line_height
    badge_height = max(54, int(height * 0.082))
    badge_gap = max(12, int(height * 0.022))
    badge_font_size = max(24, int(height * 0.043))
    total_badge_height = len(badges) * badge_height + max(0, len(badges) - 1) * badge_gap
    avatar_bottom = (avatar_box[1] + avatar_box[3]) if avatar_box else 0
    badge_y = max(int(height * 0.62), avatar_bottom + int(height * 0.025)) if avatar_box else int((height - total_badge_height) / 2)
    right_edge = width - int(width * 0.04)
    badge_x = int(width * 0.68)
    for label, fill in badges:
        draw.rounded_rectangle(
            (badge_x, badge_y, right_edge, badge_y + badge_height),
            radius=18, fill=fill,
        )
        font = ImageFont.truetype(font_path, badge_font_size)
        label = str(label or "")
        max_badge_width = right_edge - badge_x - 40
        while label and draw.textbbox((0, 0), label, font=font)[2] > max_badge_width and font.size > 18:
            font = ImageFont.truetype(font_path, font.size - 2)
        draw.text(
            (badge_x + 20, badge_y + max(0, (badge_height - font.size) // 2)),
            label, font=font, fill="#ffffff",
        )
        badge_y += badge_height + badge_gap
    if avatar_box and not background_applied and os.path.exists("avatar.png"):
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
