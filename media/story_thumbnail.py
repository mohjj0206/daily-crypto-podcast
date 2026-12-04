"""Mini Story thumbnail typography helpers with measured safe-area fitting."""

from PIL import ImageFont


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

        line_height = max(size, int(size * line_spacing))
        if len(lines) * line_height <= max_height and all(
            _text_width(draw, line, font) <= max_width for line in lines
        ):
            return font, lines

    # Last-resort small font: preserve every character and allow additional
    # lines; the caller places this in a dedicated text region with safe margins.
    font = ImageFont.truetype(font_path, int(min_size))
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
    return font, lines


def centered_text_position(draw, text, font, canvas_width, top):
    """Return a draw origin whose measured glyph bounds are centered."""
    bbox = draw.textbbox((0, 0), text, font=font)
    width = bbox[2] - bbox[0]
    return ((canvas_width - width) / 2 - bbox[0], top - bbox[1])
