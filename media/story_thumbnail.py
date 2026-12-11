"""Mini Story thumbnail typography helpers with measured safe-area fitting."""

from PIL import ImageFont


# 斷行時不可拆散的雙字詞：上一行結尾不能只剩前一個字（例如「不是」不能
# 拆成行尾「不」＋下一行開頭「是」；MVRV 封面黃字曾因此斷在「不」字中間）。
_NO_SPLIT_PAIRS = ("不是", "沒有", "不能", "不會", "不要", "不可")


def _apply_no_split_pairs(lines):
    """Move a dangling first char of a no-split pair to the next line."""
    lines = list(lines)
    for _ in range(3):
        changed = False
        for index in range(len(lines) - 1):
            current, following = lines[index], lines[index + 1]
            if not current or not following:
                continue
            for pair in _NO_SPLIT_PAIRS:
                if current.endswith(pair[0]) and following.startswith(pair[1]):
                    lines[index] = current[:-1]
                    lines[index + 1] = pair[0] + following
                    changed = True
                    break
        if not changed:
            break
    return [line for line in lines if line]


def _wrap_lines(value, draw, font, max_width):
    """Wrap char-by-char by measured width, then repair no-split pairs."""
    lines = []
    current = ""
    for char in value:
        candidate = current + char
        if current and _text_width(draw, candidate, font) > max_width:
            lines.append(current)
            current = char
        else:
            current = candidate
    if current:
        lines.append(current)
    return _apply_no_split_pairs(lines)


def _text_width(draw, text, font):
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0]


def fit_thumbnail_text(
    text,
    font_path,
    draw,
    *,
    max_width,
    max_height,
    preferred_size,
    min_size=24,
    line_spacing=1.16,
):
    """Return (font, lines) that fit without clipping or dropping source text."""
    value = str(text or "").strip()
    if not value:
        return ImageFont.truetype(font_path, preferred_size), []

    for size in range(int(preferred_size), int(min_size) - 1, -2):
        font = ImageFont.truetype(font_path, size)
        lines = _wrap_lines(value, draw, font, max_width)

        line_height = max(size, int(size * line_spacing))
        if len(lines) * line_height <= max_height and all(
            _text_width(draw, line, font) <= max_width for line in lines
        ):
            return font, lines

    # Last-resort small font: preserve every character and allow additional
    # lines; the caller places this in a dedicated text region with safe margins.
    font = ImageFont.truetype(font_path, int(min_size))
    return font, _wrap_lines(value, draw, font, max_width)


def centered_text_position(draw, text, font, canvas_width, top):
    """Return a draw origin whose measured glyph bounds are centered."""
    bbox = draw.textbbox((0, 0), text, font=font)
    width = bbox[2] - bbox[0]
    return ((canvas_width - width) / 2 - bbox[0], top - bbox[1])



def _tokens(value):
    import re

    return {
        token for token in re.findall(r"[a-z0-9]{2,}", str(value or "").lower())
        if token not in {"the", "and", "for", "with", "from", "into", "this", "that"}
    }


def select_story_thumbnail_image(story, source_assets, catalog_records, library_root):
    """Choose an already-downloaded, visually screened image matching story scenes."""
    import os

    slides = story.get("slides") or []
    scene_queries = []
    for slide in slides[:10]:
        query = " ".join(
            str(slide.get(key) or "")
            for key in ("visual_query", "visual_prompt", "broll_query", "big")
        )
        tokens = _tokens(query)
        if tokens:
            scene_queries.append(tokens)

    records_by_key = {
        str(item.get("asset_key") or ""): item
        for item in catalog_records if isinstance(item, dict)
    }
    candidates = []
    for asset in source_assets or []:
        if not isinstance(asset, dict) or asset.get("asset_type") != "image":
            continue
        record = records_by_key.get(str(asset.get("asset_key") or ""))
        if not record:
            local_name = str(asset.get("local_file") or "")
            record = next(
                (item for item in catalog_records
                 if os.path.basename(str(item.get("relative_path") or "")) == local_name),
                None,
            )
        if not record or record.get("media_type") != "image":
            continue
        relative = str(record.get("relative_path") or "").strip()
        path = os.path.join(library_root, relative) if relative else ""
        if not path or not os.path.isfile(path):
            continue
        asset_tokens = _tokens(" ".join((
            str(asset.get("search_query") or ""),
            str(asset.get("title") or ""),
            str(record.get("search_query") or ""),
            " ".join(record.get("keywords") or []),
        )))
        score = max(
            (len(asset_tokens & query_tokens) for query_tokens in scene_queries),
            default=0,
        )
        if score:
            candidates.append((score, path, asset))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def compose_thumbnail_background(image, photo_path, *, darken=0.48):
    """Crop a matched photo to 16:9 and darken it for legible headline text."""
    import os
    from PIL import Image, ImageEnhance, ImageOps

    if not photo_path or not os.path.isfile(photo_path):
        return image
    with Image.open(photo_path) as source:
        photo = ImageOps.fit(
            source.convert("RGB"), image.size,
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.45),
        )
    photo = ImageEnhance.Brightness(photo).enhance(max(0.0, min(1.0, float(darken))))
    image.paste(photo, (0, 0))
    return image
