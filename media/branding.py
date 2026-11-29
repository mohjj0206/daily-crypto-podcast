"""片尾靜態畫面與片尾影片輸出。"""

import os
import subprocess


def create_outro_frame(main_video_width, main_video_height, get_system_font_path, wrap_by_width):
    from PIL import Image, ImageDraw, ImageFont
    fp = get_system_font_path()
    image = Image.new("RGB", (main_video_width, main_video_height), "#090d16")
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 30, 1890, 1050), outline="#fbbf24", width=6)
    if os.path.exists("avatar.png"):
        with Image.open("avatar.png") as avatar:
            image.paste(
                avatar.convert("RGB").resize((390, 390), Image.LANCZOS),
                (765, 45),
            )

    draw = ImageDraw.Draw(image)
    title = "感謝收聽【幣看趨勢】｜別忘了按讚、訂閱、開啟小鈴鐺！"
    title_font = ImageFont.truetype(fp, 60)
    title_lines = wrap_by_width(draw, title, title_font, 1740)
    for line_index, line in enumerate(title_lines):
        bounds = draw.textbbox((0, 0), line, font=title_font)
        draw.text(
            (
                (main_video_width - (bounds[2] - bounds[0])) // 2,
                472 + line_index * 75,
            ),
            line,
            fill="#f8fafc",
            font=title_font,
        )
    subtitle = "留言告訴以太喵與比特汪，下一集你想看哪一顆幣？"
    subtitle_font = ImageFont.truetype(fp, 42)
    subtitle_lines = wrap_by_width(draw, subtitle, subtitle_font, 1740)
    for line_index, line in enumerate(subtitle_lines):
        bounds = draw.textbbox((0, 0), line, font=subtitle_font)
        draw.text(
            (
                (main_video_width - (bounds[2] - bounds[0])) // 2,
                630 + line_index * 57,
            ),
            line,
            fill="#fbbf24",
            font=subtitle_font,
        )

    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    overlay_draw.rectangle(
        (90, 765, 900, 1020),
        fill=(5, 8, 18, 185),
        outline=(251, 191, 36, 210),
        width=5,
    )
    overlay_draw.rectangle(
        (1020, 765, 1830, 1020),
        fill=(5, 8, 18, 185),
        outline=(56, 189, 248, 210),
        width=5,
    )
    image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    image.save("outro_frame.png")


def create_outro_video(outro_duration, main_video_width, main_video_height, video_fps, video_crf):
    """使用 outro_frame.png 輸出指定長度的 Full HD 片尾影片。"""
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
