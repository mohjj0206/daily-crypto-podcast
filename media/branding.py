"""共用品牌片尾畫面與影片輸出。"""

import os
import subprocess



def _wrap_title_lines(draw, title, font, max_width):
    """把片頭主標按實測寬度換行；量不到字寬或只有一行時保持原樣。"""
    text = str(title or "").strip()
    if not text:
        return []
    try:
        if draw.textbbox((0, 0), text, font=font)[2] <= max_width:
            return [text]
    except (AttributeError, TypeError, ValueError):
        return [text]
    lines, current = [], ""
    for char in text:
        candidate = current + char
        try:
            width = draw.textbbox((0, 0), candidate, font=font)[2]
        except (AttributeError, TypeError, ValueError):
            return [text]
        if current and width > max_width:
            lines.append(current)
            current = char
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [text]


def hook_card_title(topic, max_chars=14):
    """從本集主題取第一個完整子句做 Hook 卡標題；沒有子句就取前 14 字。"""
    import re

    raw = re.sub(r"\s+", " ", str(topic or "")).strip()
    if not raw:
        return "今日加密貨幣市場深度解析"
    for clause in re.split(r"[，。！？、；：]", raw):
        clause = clause.strip()
        if len(clause) >= 4:
            return clause[:max_chars]
    return raw[:max_chars]


def create_intro_frame(
    width,
    height,
    get_system_font_path,
    *,
    title,
    subtitle,
    title_font_size=60,
    subtitle_font_size=42,
    # Keep intro typography inside a conservative bottom-safe area; the animated
    # zoom/pan must not push the subtitle below the 16:9 frame.
    title_y=690,
    subtitle_y=770,
    background="#090d16",
    border="#fbbf24",
    accent="#38bdf8",
    border_inset=30,
    border_width=6,
    inner_frame=None,
    accent_lines=(),
    reference_width=1920,
    reference_height=1080,
    output_path="intro_frame.png",
):
    """共用品牌片頭卡片繪製器；各節目只提供文案、色彩與版型設定。"""
    from PIL import Image, ImageDraw, ImageFont

    width, height = int(width), int(height)
    scale = min(width / float(reference_width), height / float(reference_height))
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    inset = max(1, int(border_inset * scale))
    draw.rectangle(
        (inset, inset, width - inset, height - inset),
        outline=border,
        width=max(1, int(border_width * scale)),
    )

    if inner_frame:
        rectangle = tuple(int(value * scale) for value in inner_frame["rectangle"])
        draw.rectangle(
            rectangle,
            outline=inner_frame.get("color", accent),
            width=max(1, int(inner_frame.get("width", 3) * scale)),
        )
    for line in accent_lines:
        coords = tuple(int(value * scale) for value in line["coordinates"])
        draw.line(
            coords,
            fill=line.get("color", accent),
            width=max(1, int(line.get("width", 3) * scale)),
        )

    title_font = ImageFont.truetype(
        get_system_font_path(), max(1, int(title_font_size * scale))
    )
    subtitle_font = ImageFont.truetype(
        get_system_font_path(), max(1, int(subtitle_font_size * scale))
    )
    title_lines = _wrap_title_lines(
        draw, str(title), title_font, max(1, width - 2 * inset)
    )
    title_gap = max(1, int(title_font_size * scale * 1.18))
    title_block_top = int(title_y * scale) - (len(title_lines) - 1) * title_gap // 2
    for line_index, line in enumerate(title_lines):
        draw.text(
            (width // 2, title_block_top + line_index * title_gap),
            line,
            fill="#f8fafc",
            font=title_font,
            anchor="mm",
        )
    draw.text(
        (width // 2, int(subtitle_y * scale)),
        str(subtitle),
        fill=border,
        font=subtitle_font,
        anchor="mm",
    )
    image.save(output_path)
    return output_path

def _topic_bridge_avatar_layout(width, height):
    """Return a right-aligned two-host group that stays inside the title-safe frame."""
    width, height = int(width), int(height)
    avatar_size = max(1, int(min(height * 0.34, width * 0.18)))
    avatar_gap = max(1, int(width * 0.018))
    avatar_margin = max(1, int(width * 0.055))
    group_width = avatar_size * 2 + avatar_gap
    start_x = width - avatar_margin - group_width
    avatar_y = int(height * 0.27)
    return avatar_size, avatar_y, (start_x, start_x + avatar_size + avatar_gap)


def create_topic_bridge_video(
    title,
    subtitle,
    get_system_font_path,
    *,
    output_path="topic_bridge.mp4",
    frame_path="topic_bridge.png",
    width=1920,
    height=1080,
    duration=4.5,
    fps=24,
    crf="19",
    ffmpeg="ffmpeg",
    cat_avatar_path="cat_single.png",
    dog_avatar_path="dog_single.png",
):
    """Render a cinematic topic hand-off with both channel hosts and a moving light sweep."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    width, height = int(width), int(height)
    duration, fps = float(duration), int(fps)
    if width <= 0 or height <= 0 or duration <= 0 or fps <= 0:
        raise ValueError("主題轉場的尺寸、長度與 FPS 必須大於 0。")

    image = Image.new("RGB", (width, height), "#071426")
    draw = ImageDraw.Draw(image)
    # Layered diagonal light fields create depth without using a static blue card.
    for offset in range(-height, width, 8):
        alpha = max(0, 18 - abs(offset - width * 0.5) / max(1, width) * 18)
        color = (8 + int(alpha * 0.2), 24 + int(alpha * 0.7), 43 + int(alpha))
        draw.line((offset, 0, offset + height, height), fill=color, width=3)
    inset = int(width * 0.055)
    draw.rounded_rectangle(
        (inset, inset, width - inset, height - inset),
        radius=30, outline="#294766", width=3,
    )
    draw.rectangle((inset, int(height * 0.235), inset + 12, int(height * 0.78)), fill="#fbbf24")
    font_path = get_system_font_path()
    label_font = ImageFont.truetype(font_path, max(22, int(height * 0.027)))
    title_font_size = int(height * 0.075)
    title_text = str(title or "本集深度解析").strip()
    title_font = ImageFont.truetype(font_path, title_font_size)
    max_width = int(width * 0.43)

    def wrap_text(text, font, limit):
        lines, current = [], ""
        for char in text:
            candidate = current + char
            if current and draw.textbbox((0, 0), candidate, font=font)[2] > limit:
                lines.append(current)
                current = char
            else:
                current = candidate
        if current:
            lines.append(current)
        return lines

    title_lines = wrap_text(title_text, title_font, max_width)
    while (len(title_lines) > 5 or any(draw.textbbox((0, 0), line, font=title_font)[2] > max_width for line in title_lines)) and title_font_size > 32:
        title_font_size -= 2
        title_font = ImageFont.truetype(font_path, title_font_size)
        title_lines = wrap_text(title_text, title_font, max_width)

    draw.text((int(width * 0.105), int(height * 0.255)), "本集焦點  /  DEEP DIVE", font=label_font, fill="#7dd3fc")
    title_y = int(height * 0.33)
    title_gap = int(title_font_size * 1.16)
    for index, line in enumerate(title_lines):
        draw.text((int(width * 0.105), title_y + index * title_gap), line, font=title_font, fill="#f8fafc",
                  stroke_width=1, stroke_fill="#071426")

    subtitle_text = str(subtitle or "以太喵 × 比特汪，帶你拆解事件背後的關鍵").strip()
    subtitle_font_size = max(22, int(height * 0.028))
    subtitle_font = ImageFont.truetype(font_path, subtitle_font_size)
    subtitle_lines = wrap_text(subtitle_text, subtitle_font, max_width)
    while len(subtitle_lines) > 3 and subtitle_font_size > 22:
        subtitle_font_size -= 2
        subtitle_font = ImageFont.truetype(font_path, subtitle_font_size)
        subtitle_lines = wrap_text(subtitle_text, subtitle_font, max_width)
    for line_index, line in enumerate(subtitle_lines):
        draw.text(
            (int(width * 0.108), int(height * 0.70) + line_index * int(height * 0.036)),
            line, font=subtitle_font, fill="#c7d8eb",
        )
    # The two hosts are visible during the hand-off, not merely named in copy.
    avatar_size, avatar_y, avatar_xs = _topic_bridge_avatar_layout(width, height)
    for avatar_path, avatar_x, host_label in (
        (cat_avatar_path, avatar_xs[0], "以太喵"),
        (dog_avatar_path, avatar_xs[1], "比特汪"),
    ):
        if not os.path.isfile(avatar_path):
            continue
        try:
            with Image.open(avatar_path) as source:
                avatar = ImageOps.fit(source.convert("RGBA"), (avatar_size, avatar_size))
            mask = Image.new("L", (avatar_size, avatar_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, avatar_size - 1, avatar_size - 1), fill=255)
            avatar.putalpha(mask)
            image.paste(avatar, (avatar_x, avatar_y), avatar)
            draw.ellipse(
                (avatar_x, avatar_y, avatar_x + avatar_size - 1, avatar_y + avatar_size - 1),
                outline="#fbbf24", width=max(3, int(height * 0.004)),
            )
            bounds = draw.textbbox((0, 0), host_label, font=label_font)
            draw.text(
                (avatar_x + (avatar_size - (bounds[2] - bounds[0])) / 2,
                 avatar_y + avatar_size + int(height * 0.025)),
                host_label, font=label_font, fill="#f8fafc",
            )
        except (OSError, ValueError):
            continue
    draw.line((int(width * 0.105), int(height * 0.86), int(width * 0.91), int(height * 0.86)),
              fill="#31516f", width=3)
    draw.rectangle((int(width * 0.105), int(height * 0.857), int(width * 0.30), int(height * 0.863)),
                   fill="#fbbf24")
    os.makedirs(os.path.dirname(frame_path) or ".", exist_ok=True)
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    image.save(frame_path, format="PNG")

    zoom_filter = (
        f"zoompan=z='min(zoom+0.00035,1.015)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={width}x{height}:fps={fps},"
        f"drawbox=x='-iw*0.22+(iw*1.22)*t/{duration:.4f}':y=0:w='iw*0.22':h=ih:color=0x38bdf8@0.13:t=fill,"
        f"drawbox=x='-iw*0.30+(iw*1.30)*t/{duration:.4f}':y=ih*0.24:w='iw*0.035':h=ih*0.52:color=0xfbbf24@0.22:t=fill,"
        "fade=t=in:st=0:d=0.45,"
        f"fade=t=out:st={max(0.0, duration - 0.55):.3f}:d=0.55,"
        "format=yuv420p"
    )
    subprocess.run(
        [
            ffmpeg, "-y", "-loop", "1", "-framerate", str(fps), "-i", frame_path,
            "-t", f"{duration:.3f}", "-vf", zoom_filter, "-an",
            "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_path,
        ],
        check=True,
    )
    return output_path



ENDING_CTA_TITLE = "感謝收聽《幣看深潛》｜別忘了按讚、訂閱、開啟小鈴鐺！"
ENDING_CTA_SUBTITLE = "留言告訴以太喵與比特汪，下一集你想看哪一顆幣？"


def create_outro_frame(
    main_video_width,
    main_video_height,
    get_system_font_path,
    wrap_by_width,
    *,
    title=ENDING_CTA_TITLE,
    subtitle=ENDING_CTA_SUBTITLE,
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

    avatar_size = avatar_size or int(440 * scale)
    # 2026-12-13：logo 預設 y 從 28 改為金框下方。舊值 28 與頂部金框
    # （inset=30、線寬 6，約 y=27–33）重疊，logo 的不透明黑底把頂部金框
    # 中央 440px（x=740–1179）壓出缺口。改為 inset 下方留 18px 空隙。
    if avatar_position is None:
        avatar_position = ((width - avatar_size) // 2, inset + max(8, int(18 * scale)))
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
    title_y = int(title_y if title_y is not None else 520 * scale)
    title_gap = int(title_line_gap or 75 * scale)
    for index, line in enumerate(title_lines):
        bounds = draw.textbbox((0, 0), line, font=title_font)
        draw.text(((width - (bounds[2] - bounds[0])) // 2, title_y + index * title_gap),
                  line, fill=title_color, font=title_font)

    subtitle_lines = wrap_by_width(draw, subtitle, subtitle_font, max_width)
    subtitle_y = int(subtitle_y if subtitle_y is not None else 675 * scale)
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
            overlay_draw.rounded_rectangle(
                rectangle, radius=max(4, int(panel.get("radius", 18) * scale)),
                fill=fill, outline=outline, width=max(1, int(panel.get("width", 4) * scale)),
            )
        image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
        draw = ImageDraw.Draw(image)
        for panel in panels:
            panel_text = str(panel.get("text") or "").strip()
            if not panel_text:
                continue
            left, top, right, bottom = tuple(int(value * scale) for value in panel["rectangle"])
            panel_font_size = max(1, int(panel.get("font_size", 36) * scale))
            panel_font = ImageFont.truetype(fp, panel_font_size)
            panel_lines = wrap_by_width(
                draw, panel_text, panel_font,
                max(1, right - left - int(48 * scale)),
            )
            line_gap = int(panel.get("line_gap", 44) * scale)
            total_height = max(0, len(panel_lines) - 1) * line_gap + panel_font_size
            text_y = top + max(0, (bottom - top - total_height) // 2)
            for line_index, line in enumerate(panel_lines):
                bounds = draw.textbbox((0, 0), line, font=panel_font)
                text_x = left + (right - left - (bounds[2] - bounds[0])) // 2
                draw.text(
                    (text_x, text_y + line_index * line_gap), line,
                    fill=panel.get("text_color", title_color), font=panel_font,
                )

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
        f"scale={int(main_video_width)}:{int(main_video_height)}:flags=lanczos,setsar=1,"
        f"drawbox=x='-iw*0.2+(iw*1.2)*t/{duration:.4f}':y=0:w='iw*0.16':h=ih:color=0x38bdf8@0.08:t=fill,"
        f"fps={video_fps},"
        f"fade=t=in:st=0:d={fade_in_duration:g},"
        f"fade=t=out:st={fade_out_start:g}:d={fade_out_duration:g},"
        "format=yuv420p"
    )
    os.makedirs("assets/branding", exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loop", "1", "-framerate", str(video_fps),
            "-i", "outro_frame.png", "-t", f"{duration:g}",
            "-vf", video_filter,
            "-an", "-r", str(video_fps), "-c:v", "libx264",
            "-preset", "medium", "-crf", str(video_crf),
            "-pix_fmt", "yuv420p", "outro.mp4",
        ],
        check=True,
    )
    if os.path.isfile("outro.mp4"):
        import shutil
        shutil.copy2("outro.mp4", "assets/branding/main_outro.mp4")




def probe_media_duration(path, *, ffprobe="ffprobe"):
    """以 ffprobe 取得媒體實際秒數，禁止用設定值猜測時間軸。"""
    value = subprocess.check_output(
        [
            ffprobe, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ]
    ).decode().strip()
    duration = float(value)
    if duration <= 0:
        raise RuntimeError(f"媒體長度無效：{path}")
    return duration


def probe_video_frame_count(path, *, ffprobe="ffprobe"):
    """取得可解碼影片影格數，供循環動畫建立正確 loop 長度。"""
    value = subprocess.check_output(
        [
            ffprobe, "-v", "error", "-select_streams", "v:0",
            "-count_frames", "-show_entries", "stream=nb_read_frames",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ]
    ).decode().strip()
    count = int(value or 0)
    if count <= 0:
        raise RuntimeError(f"影片沒有可解碼影格：{path}")
    return count


def prepare_intro_audio(
    source_path="info.mp3",
    output_path="intro_cut.mp3",
    *,
    target_duration=15.0,
    fade_duration=1.5,
    sample_rate=24000,
    channels=1,
    bitrate="64k",
    loop_source=False,
    ffmpeg="ffmpeg",
):
    """統一裁切／補足片頭音訊、淡出及輸出格式，回傳實際輸出秒數。"""
    duration = float(target_duration)
    if duration <= 0:
        raise ValueError("片頭音訊目標長度必須大於 0。")
    source_duration = probe_media_duration(source_path)
    fade = min(max(0.0, float(fade_duration)), duration, duration if loop_source else source_duration)
    fade_start = max(0.0, duration - fade) if loop_source else max(
        0.0, min(duration - fade, source_duration - fade)
    )
    audio_filters = []
    if fade > 0:
        audio_filters.append(f"afade=t=out:st={fade_start:.3f}:d={fade:.3f}")
    audio_filters.append(f"apad=whole_dur={duration:g}")
    input_loop_args = ["-stream_loop", "-1"] if loop_source else []
    subprocess.run(
        [
            ffmpeg, "-y", *input_loop_args, "-i", source_path, "-t", f"{duration:g}",
            "-af", ",".join(audio_filters),
            "-ar", str(sample_rate), "-ac", str(channels),
            "-c:a", "libmp3lame", "-b:a", str(bitrate), output_path,
        ],
        check=True,
    )
    actual_duration = probe_media_duration(output_path)
    if output_path == "intro_cut.mp3" and os.path.isfile(output_path):
        os.makedirs("assets/branding", exist_ok=True)
        import shutil
        shutil.copy2(output_path, "assets/branding/main_intro_theme.mp3")
    return actual_duration



# P0：主片前 3 秒固定為 Hook 卡，之後才接品牌動畫；總片頭長度不變。
HOOK_CARD_SECONDS = 3.0

# 片頭 Hook 卡報導定位句（CHANNEL_STANCE）：只改範本文字，不改片頭片尾
# 影片本身（總長、Hook 卡秒數、品牌動畫皆不變）。
HOOK_CARD_REPORTING_LINE = "以太喵 × 比特汪｜報導與整理公開研究新聞，不構成投資建議"


def create_hook_card_frame(
    width,
    height,
    get_system_font_path,
    *,
    title,
    stat_line="",
    reporting_line=HOOK_CARD_REPORTING_LINE,
    title_font_size=None,
    stat_font_size=None,
    cat_avatar_path="cat_single.png",
    dog_avatar_path="dog_single.png",
    background="#090d16",
    border="#fbbf24",
    output_path="hook_card.png",
):
    """P0：前 3 秒全幅主標題卡。標題字高至少佔畫面高 12%，兩位主持人合併寬度
    超過畫面寬度三分之一，數據行直接放本集最強數字；品牌名只留小字在底部。"""
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    width, height = int(width), int(height)
    title_font_size = int(title_font_size or max(130, height * 0.12))
    stat_font_size = int(stat_font_size or max(44, height * 0.045))
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    inset = max(12, int(width * 0.03))
    draw.rectangle(
        (inset, inset, width - inset, height - inset),
        outline=border, width=max(2, int(height * 0.006)),
    )
    font_path = get_system_font_path()
    title_font = ImageFont.truetype(font_path, title_font_size)
    title_lines = _wrap_title_lines(
        draw, str(title), title_font, max(1, width - 2 * inset - 40)
    )
    title_gap = int(title_font_size * 1.18)
    title_y = int(height * 0.16)
    for line_index, line in enumerate(title_lines):
        draw.text(
            (width // 2, title_y + line_index * title_gap),
            line, fill="#f8fafc", font=title_font, anchor="mm",
        )
    avatar_size = max(1, int(min(height * 0.34, width * 0.18)))
    avatar_gap = max(1, int(width * 0.02))
    group_width = avatar_size * 2 + avatar_gap
    avatar_y = title_y + len(title_lines) * title_gap + int(height * 0.05)
    avatar_xs = (
        (width - group_width) // 2,
        (width - group_width) // 2 + avatar_size + avatar_gap,
    )
    for avatar_path, avatar_x in (
        (cat_avatar_path, avatar_xs[0]),
        (dog_avatar_path, avatar_xs[1]),
    ):
        if not os.path.isfile(avatar_path):
            continue
        with Image.open(avatar_path) as source:
            avatar = ImageOps.fit(source.convert("RGBA"), (avatar_size, avatar_size))
        mask = Image.new("L", (avatar_size, avatar_size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, avatar_size - 1, avatar_size - 1), fill=255)
        avatar.putalpha(mask)
        image.paste(avatar, (avatar_x, avatar_y), avatar)
        draw.ellipse(
            (avatar_x, avatar_y, avatar_x + avatar_size - 1, avatar_y + avatar_size - 1),
            outline=border, width=max(3, int(height * 0.004)),
        )
    if stat_line:
        stat_font = ImageFont.truetype(font_path, stat_font_size)
        stat_y = avatar_y + avatar_size + int(height * 0.06)
        draw.text(
            (width // 2, stat_y), str(stat_line),
            fill="#fbbf24", font=stat_font, anchor="mm",
        )
    brand_font = ImageFont.truetype(font_path, max(20, int(height * 0.028)))
    if reporting_line:
        reporting_font = ImageFont.truetype(font_path, max(18, int(height * 0.026)))
        draw.text(
            (width // 2, int(height * 0.885)), str(reporting_line),
            fill="#cbd5e1", font=reporting_font, anchor="mm",
        )
    draw.text(
        (width // 2, int(height * 0.93)), "《幣看深潛》｜以太喵 × 比特汪",
        fill="#94a3b8", font=brand_font, anchor="mm",
    )
    image.save(output_path)
    return output_path, {
        "title": str(title),
        "title_font_size": title_font_size,
        "title_height_ratio": round(title_font_size / float(height), 3),
        "avatar_group_width_ratio": round(group_width / float(width), 3),
        "stat_line": str(stat_line),
        "reporting_line": str(reporting_line or ""),
        "duration_seconds": HOOK_CARD_SECONDS,
    }


def build_intro_animation_filter(width, height, duration, fps, frame_count, *,
                                 box_width_ratio=0.34, box_height_ratio=0.55):
    """Create a proportional, contain-only intro overlay; source frames are never cropped."""
    width, height = int(width), int(height)
    duration, fps, frame_count = float(duration), int(fps), int(frame_count)
    if min(width, height, duration, fps, frame_count) <= 0 or min(box_width_ratio, box_height_ratio) <= 0:
        raise ValueError("片頭合成尺寸、長度、FPS 與影格數都必須大於 0。")
    box = max(2, int(min(width * box_width_ratio, height * box_height_ratio)) // 2 * 2)
    x = max(0, ((width - box) // 2) // 2 * 2)
    y = max(0, int(height * 0.05) // 2 * 2)
    if x + box > width or y + box > height:
        raise ValueError("片頭動畫安全框超出影片畫布。")
    graph = (
        f"[1:v]setpts=PTS-STARTPTS,scale={box}:{box}:force_original_aspect_ratio=decrease:flags=lanczos,"
        f"pad={box}:{box}:(ow-iw)/2:(oh-ih)/2:color=0x090d16,setsar=1,"
        "split=2[forward][backward];[backward]reverse,setpts=PTS-STARTPTS[reversed];"
        f"[forward][reversed]concat=n=2:v=1:a=0,loop=loop=-1:size={frame_count * 2}:start=0,"
        f"fps={fps},trim=duration={duration:.6f},setpts=PTS-STARTPTS[animation];"
        f"[0:v]scale={width}:{height}:flags=lanczos,setsar=1[base];"
        f"[base][animation]overlay={x}:{y}:shortest=1,"
        f"fade=t=out:st={max(0.0, duration - 1.0):.6f}:d=1,format=yuv420p[output]"
    )
    return graph, {"box": box, "x": x, "y": y}


def render_intro_video(
    input_args,
    filter_complex,
    output_label,
    output_path="intro.mp4",
    *,
    duration=15.0,
    fps=24,
    crf="18",
    preset="medium",
    ffmpeg="ffmpeg",
):
    """共用片頭 FFmpeg 輸出器；節目只提供視覺 filter graph 與輸入素材。"""
    duration = float(duration)
    if duration <= 0:
        raise ValueError("片頭影片長度必須大於 0。")
    command = [
        ffmpeg, "-y", *list(input_args),
        "-filter_complex", filter_complex,
        "-map", f"[{output_label}]",
        "-an", "-t", f"{duration:g}", "-r", str(fps),
        "-c:v", "libx264", "-preset", str(preset), "-crf", str(crf),
        "-pix_fmt", "yuv420p", output_path,
    ]
    subprocess.run(command, check=True)
    if output_path == "intro.mp4" and os.path.isfile(output_path):
        os.makedirs("assets/branding", exist_ok=True)
        import shutil
        shutil.copy2(output_path, "assets/branding/main_intro.mp4")
    return output_path


def render_intro_with_hook_card(
    *,
    width,
    height,
    get_system_font_path,
    hook_title,
    stat_line,
    intro_input_args,
    intro_filter,
    duration=15.0,
    fps=24,
    crf="18",
    preset="medium",
    ffmpeg="ffmpeg",
    output_path="intro.mp4",
    reporting_line=HOOK_CARD_REPORTING_LINE,
):
    """P0：片頭前 HOOK_CARD_SECONDS 秒是全幅 Hook 卡，之後才接品牌動畫。

    總片頭長度不變（預設 15 秒），下游的片頭音訊、字幕錨點與章節都不用改：
    Hook 卡 3 秒 + 品牌動畫 (duration - 3) 秒，兩段同規格再接合。
    """
    duration = float(duration)
    if duration <= HOOK_CARD_SECONDS:
        raise ValueError("片頭總長必須大於 Hook 卡秒數。")
    _, hook_audit = create_hook_card_frame(
        width, height, get_system_font_path,
        title=hook_title, stat_line=stat_line,
        reporting_line=reporting_line,
        output_path="hook_card.png",
    )
    subprocess.run(
        [
            ffmpeg, "-y", "-loop", "1", "-framerate", str(fps),
            "-i", "hook_card.png", "-t", f"{HOOK_CARD_SECONDS:.3f}",
            "-r", str(fps), "-c:v", "libx264", "-preset", str(preset),
            "-crf", str(crf), "-pix_fmt", "yuv420p", "hook_card.mp4",
        ],
        check=True,
    )
    render_intro_video(
        intro_input_args, intro_filter, "output", "intro_body.mp4",
        duration=duration - HOOK_CARD_SECONDS, fps=fps, crf=crf, preset=preset,
        ffmpeg=ffmpeg,
    )
    with open("intro_concat.txt", "w", encoding="utf-8") as concat_file:
        concat_file.write("file 'hook_card.mp4'\nfile 'intro_body.mp4'\n")
    subprocess.run(
        [
            ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", "intro_concat.txt",
            "-c", "copy", output_path,
        ],
        check=True,
    )
    if output_path == "intro.mp4" and os.path.isfile(output_path):
        os.makedirs("assets/branding", exist_ok=True)
        import shutil
        shutil.copy2(output_path, "assets/branding/main_intro.mp4")
    return output_path, dict(hook_audit, intro_duration_seconds=duration)


def create_short_outro_video(
    *,
    output_path="assets/branding/short_outro.mp4",
    frame_path="assets/branding/short_outro_frame.png",
    cat_avatar_path="cat_single.png",
    dog_avatar_path="dog_single.png",
    get_system_font_path=None,
    width=1080,
    height=1920,
    duration=3.0,
    fps=30,
    crf="22",
    ffmpeg="ffmpeg",
    bed_audio_path=None,
    bed_volume=0.25,
):
    """Build the reusable vertical Shorts end card from tracked mascot art.

    預設仍是靜音片尾（其他管線的舊行為不變）。傳 bed_audio_path 時，
    片尾改帶該音樂（截到 duration 秒、音量 bed_volume，預設 0.25 與
    主片墊音一致），不再是數位靜音——Daily Shorts run 49093969374 的
    11 秒靜音有一半來自這 3 秒靜音品牌片尾（2026-12-13 修復）。
    """
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    os.makedirs(os.path.dirname(frame_path) or ".", exist_ok=True)
    image = Image.new("RGB", (int(width), int(height)), "#07101f")
    draw = ImageDraw.Draw(image)
    for y in range(int(height)):
        ratio = y / max(1, int(height))
        draw.line((0, y, int(width), y), fill=(7, int(16 + 12 * ratio), int(31 + 18 * ratio)))
    inset = int(width * 0.055)
    draw.rounded_rectangle(
        (inset, inset, int(width) - inset, int(height) - inset),
        radius=34, outline="#fbbf24", width=6,
    )

    avatar_size = int(width * 0.31)
    avatar_y = int(height * 0.19)
    gap = int(width * 0.045)
    positions = [
        (int(width / 2 - gap / 2 - avatar_size), avatar_y),
        (int(width / 2 + gap / 2), avatar_y),
    ]
    for path, position in ((cat_avatar_path, positions[0]), (dog_avatar_path, positions[1])):
        if not os.path.isfile(path):
            continue
        with Image.open(path) as source:
            avatar = ImageOps.fit(source.convert("RGBA"), (avatar_size, avatar_size))
        mask = Image.new("L", (avatar_size, avatar_size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, avatar_size - 1, avatar_size - 1), fill=255)
        avatar.putalpha(mask)
        image.paste(avatar, position, avatar)

    font_path = None
    if callable(get_system_font_path):
        try:
            font_path = get_system_font_path()
        except (RuntimeError, OSError):
            font_path = None
    if font_path and os.path.isfile(font_path):
        title_font = ImageFont.truetype(font_path, int(width * 0.075))
        body_font = ImageFont.truetype(font_path, int(width * 0.048))
    else:
        # The production image includes Noto Sans CJK. Keep the helper testable
        # in the lightweight CI profile, where only Latin fallback fonts exist.
        title = "WATCH THE FULL EPISODE"
        subtitle = "FOLLOW / SUBSCRIBE / DEEP DIVE"
        title_font = ImageFont.load_default()
        body_font = ImageFont.load_default()
    draw = ImageDraw.Draw(image)
    title = "完整分析看主片"
    subtitle = "追蹤訂閱《幣看深潛》"
    for text, font, y, fill in (
        (title, title_font, int(height * 0.55), "#f8fafc"),
        (subtitle, body_font, int(height * 0.64), "#fbbf24"),
    ):
        bounds = draw.textbbox((0, 0), text, font=font)
        draw.text(((int(width) - (bounds[2] - bounds[0])) // 2, y), text, fill=fill, font=font)

    image.save(frame_path)
    if bed_audio_path and os.path.isfile(bed_audio_path):
        # 循環讀取再截到片尾長：即使傳入的音樂比片尾短也不會把片尾截短。
        audio_inputs = ["-stream_loop", "-1", "-i", str(bed_audio_path)]
        audio_filters = [
            f"[1:a]volume={float(bed_volume):.4f},atrim=0:{float(duration):.3f},"
            "aformat=sample_rates=48000:channel_layouts=stereo[a]"
        ]
        audio_map = ["-map", "[a]"]
    else:
        audio_inputs = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        audio_filters = []
        audio_map = ["-map", "1:a"]
    subprocess.run(
        [
            ffmpeg, "-y", "-loop", "1", "-framerate", str(fps), "-i", frame_path,
            *audio_inputs,
            "-t", f"{float(duration):.3f}",
            "-filter_complex",
            ";".join([
                f"[0:v]scale={int(width)}:{int(height)}:flags=lanczos,zoompan=z='min(zoom+0.0005,1.02)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={int(width)}x{int(height)}:fps={fps},drawbox=x='-iw*0.2+(iw*1.2)*t/{float(duration):.4f}':y=0:w='iw*0.16':h=ih:color=0x38bdf8@0.09:t=fill,fps={fps},format=yuv420p[v]",
                *audio_filters,
            ]),
            "-map", "[v]", *audio_map,
            "-r", str(fps), "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
            "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart",
            output_path,
        ],
        check=True,
    )
    return output_path


def normalize_short_audio_for_concat(
    input_path,
    output_path,
    *,
    sample_rate=48000,
    channels=2,
    bitrate="128k",
    ffmpeg="ffmpeg",
):
    """Normalize Shorts audio streams so silent outro MP4s concatenate reliably."""
    subprocess.run(
        [
            ffmpeg, "-y", "-i", input_path,
            "-map", "0:v:0", "-map", "0:a:0",
            "-c:v", "copy",
            "-af", f"aresample={int(sample_rate)}:async=1",
            "-ar", str(int(sample_rate)), "-ac", str(int(channels)),
            "-c:a", "aac", "-b:a", str(bitrate),
            "-movflags", "+faststart", output_path,
        ],
        check=True,
    )
    return output_path
