"""共用品牌片尾畫面與影片輸出。"""

import os
import subprocess


def create_outro_frame(
    main_video_width,
    main_video_height,
    get_system_font_path,
    wrap_by_width,
    *,
    title="感謝收聽【幣看趨勢】｜別忘了按讚、訂閱、開啟小鈴鐺！",
    subtitle="留言告訴以太喵與比特汪，下一集你想看哪一顆幣？",
    avatar_path="avatar.png",
    background="#090d16",
    border="#fbbf24",
    title_color="#f8fafc",
    subtitle_color="#fbbf24",
    avatar_size=None,
    avatar_position=None,
    title_font_size=None,
    subtitle_font_size=None,
    title_y=None,
    subtitle_y=None,
    title_line_gap=None,
    subtitle_line_gap=None,
    safe_width=None,
    panels=(),
    output_path="outro_frame.png",
):
    """依共用品牌規則繪製片尾；各節目可調整文案與版型，不必複製繪圖流程。"""
    from PIL import Image, ImageDraw, ImageFont

    width, height = int(main_video_width), int(main_video_height)
    fp = get_system_font_path()
    scale = min(width / 1920.0, height / 1080.0)
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    inset = max(12, int(30 * scale))
    draw.rectangle((inset, inset, width - inset, height - inset), outline=border, width=max(2, int(6 * scale)))

    avatar_size = avatar_size or int(390 * scale)
    if avatar_position is None:
        avatar_position = ((width - avatar_size) // 2, int(45 * scale))
    if avatar_path and os.path.exists(avatar_path):
        with Image.open(avatar_path) as avatar:
            image.paste(
                avatar.convert("RGB").resize((avatar_size, avatar_size), Image.Resampling.LANCZOS),
                avatar_position,
            )

    draw = ImageDraw.Draw(image)
    title_font = ImageFont.truetype(fp, int(title_font_size or 60 * scale))
    subtitle_font = ImageFont.truetype(fp, int(subtitle_font_size or 42 * scale))
    max_width = int(safe_width or 1740 * scale)
    title_lines = wrap_by_width(draw, title, title_font, max_width)
    title_y = int(title_y if title_y is not None else 472 * scale)
    title_gap = int(title_line_gap or 75 * scale)
    for index, line in enumerate(title_lines):
        bounds = draw.textbbox((0, 0), line, font=title_font)
        draw.text(((width - (bounds[2] - bounds[0])) // 2, title_y + index * title_gap),
                  line, fill=title_color, font=title_font)

    subtitle_lines = wrap_by_width(draw, subtitle, subtitle_font, max_width)
    subtitle_y = int(subtitle_y if subtitle_y is not None else 630 * scale)
    subtitle_gap = int(subtitle_line_gap or 57 * scale)
    for index, line in enumerate(subtitle_lines):
        bounds = draw.textbbox((0, 0), line, font=subtitle_font)
        draw.text(((width - (bounds[2] - bounds[0])) // 2, subtitle_y + index * subtitle_gap),
                  line, fill=subtitle_color, font=subtitle_font)

    if panels:
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        overlay_draw = ImageDraw.Draw(overlay)
        for panel in panels:
            rectangle = tuple(int(value * scale) for value in panel["rectangle"])
            fill = tuple(panel.get("fill", (5, 8, 18, 185)))
            outline = tuple(panel.get("outline", (251, 191, 36, 210)))
            overlay_draw.rectangle(rectangle, fill=fill, outline=outline, width=max(1, int(panel.get("width", 4) * scale)))
        image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")

    image.save(output_path)
    return output_path


def create_outro_video(outro_duration, main_video_width, main_video_height, video_fps, video_crf):
    """以統一編碼、淡入淡出與輸出規格產生片尾影片。"""
    duration = max(0.1, float(outro_duration))
    fade_in_duration = min(1.0, duration)
    fade_out_duration = min(2.0, duration)
    fade_out_start = max(0.0, duration - fade_out_duration)
    video_filter = (
        f"scale={int(main_video_width)}:{int(main_video_height)}:flags=lanczos,"
        f"fps={video_fps},"
        f"fade=t=in:st=0:d={fade_in_duration:g},"
        f"fade=t=out:st={fade_out_start:g}:d={fade_out_duration:g},"
        "format=yuv420p"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-loop", "1", "-framerate", str(video_fps),
            "-i", "outro_frame.png", "-t", f"{duration:g}",
            "-vf", video_filter,
            "-an", "-r", str(video_fps), "-c:v", "libx264",
            "-tune", "stillimage", "-preset", "medium", "-crf", str(video_crf),
            "-pix_fmt", "yuv420p", "outro.mp4",
        ],
        check=True,
    )
