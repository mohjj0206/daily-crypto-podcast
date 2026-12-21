"""教學與廣播口播字幕的 ASS 檔案產生。"""

import re
from media.subtitles import (
    allocate_single_line_caption_events,
    build_caption_lines,
    clean_caption_text,
    highlight_ass_keywords,
    split_caption_by_pixel_width,
    split_caption_sentences,
)


def write_broadcast_ass(path, timed_lines, start_time, *, presentation, opencc_class, image_class, image_draw_class, image_font_class, get_system_font_path, main_video_width, main_video_height, punctuation_pattern, keyword_pattern, fmt_ass_t):
    OpenCC = opencc_class
    MAIN_VIDEO_WIDTH = main_video_width
    MAIN_VIDEO_HEIGHT = main_video_height
    punct_pat = punctuation_pattern
    kw_pat = keyword_pattern
    """66pt 底部字幕，左右讓開頭像，與每日晨報同一套安全區。"""
    cc = OpenCC("s2twp")
    caption_font = image_font_class.truetype(get_system_font_path(), 66)
    caption_measure = image_draw_class.Draw(image_class.new("RGB", (1, 1)))
    caption_max_width = MAIN_VIDEO_WIDTH - 480
    events = []
    subtitle_timeline = []
    clock = start_time
    for spoken, duration in timed_lines:
        text = presentation.strip_bracket_tags(presentation.display_text(spoken))

        def _measure_broadcast_caption(value):
            box = caption_measure.textbbox((0, 0), value, font=caption_font)
            return box[2] - box[0]

        pieces = build_caption_lines(
            cc.convert(text),
            _measure_broadcast_caption,
            caption_max_width,
            wrap_fn=lambda segment: split_caption_by_pixel_width(
                caption_measure, segment, caption_font, caption_max_width
            ),
        )
        pieces = [re.sub(r"\s+", " ", piece).strip() for piece in pieces if piece.strip()]
        if duration <= 0 or not pieces:
            clock += max(duration, 0)
            continue
        timed_pieces = allocate_single_line_caption_events(
            pieces, clock, clock + duration,
            weight_fn=lambda piece: len(presentation.pronounce_for_tts(piece)),
        )
        for piece, segment_cur, sub_end in timed_pieces:
            # Shared cleanup preserves decimal/grouping separators while removing
            # spoken punctuation; a blanket punctuation regex split 570，332 into two values.
            sub_txt = clean_caption_text(piece)
            sub_txt = presentation.strip_bracket_tags(sub_txt)
            if not sub_txt:
                continue
            highlighted = highlight_ass_keywords(sub_txt, kw_pat, base_colour="&H00FFFFFF&")
            events.append(
                f"Dialogue: 0,{fmt_ass_t(segment_cur)},{fmt_ass_t(sub_end)},Default,,0,0,0,,{{\\an2\\q2\\pos({MAIN_VIDEO_WIDTH // 2},{round(MAIN_VIDEO_HEIGHT * 0.95)})}}{highlighted}"
            )
            subtitle_timeline.append({
                "segment": len(subtitle_timeline) + 1,
                "start_seconds": round(segment_cur, 3),
                "end_seconds": round(sub_end, 3),
                "text": sub_txt,
            })
            segment_cur = sub_end
        clock += duration
    header = (
        f"[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {MAIN_VIDEO_WIDTH}\nPlayResY: {MAIN_VIDEO_HEIGHT}\nWrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans CJK TC,66,&H00FFFFFF,&H000000FF,&H00000000,"
        # BorderStyle=3 不透明底襯盒＋邊距 360 避開 310px 主持
        # （2026-12-22 整片審計：字幕無底襯不可讀、主持放大）
        "&H99000000,0,0,0,0,100,100,0,0,3,3,0,2,360,360,60,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(header + "\n".join(events))
    return subtitle_timeline
