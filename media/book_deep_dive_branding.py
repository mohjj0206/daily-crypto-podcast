"""Book Deep Dive 專屬固定品牌片頭／片尾。

視覺使用專案既有雙主持人素材；音訊不在片段內重複混音，
最終合成時沿用 Mini Story 已完成的原始音軌，確保音樂完全一致。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

# 好書深潛片頭 8 秒（Mo 2026-12-16 縮短；與來源片頭同長，置換才對齊）
from media.branding import LONGFORM_INTRO_SECONDS

INTRO_SECONDS = LONGFORM_INTRO_SECONDS
OUTRO_SECONDS = 12.0
OUTRO_PAUSE_SECONDS = 1.5
OUTRO_MUSIC_SECONDS = OUTRO_SECONDS - OUTRO_PAUSE_SECONDS
FPS = 24
WIDTH = 1920
HEIGHT = 1080


def _font(root: Path, size: int):
    import media_engine
    return ImageFont.truetype(media_engine.get_system_font_path(), size)


def _mascot(canvas: Image.Image, path: Path, center: tuple[int, int], size: int, ring: str):
    if not path.is_file():
        return
    with Image.open(path) as source:
        avatar = ImageOps.fit(source.convert("RGBA"), (size, size), centering=(0.5, 0.45))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((2, 2, size - 3, size - 3), fill=255)
    avatar.putalpha(mask)
    x, y = center[0] - size // 2, center[1] - size // 2
    canvas.paste(avatar, (x, y), avatar)
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((x - 7, y - 7, x + size + 7, y + size + 7), outline=ring, width=7)


def _draw_network(draw: ImageDraw.ImageDraw, *, offset: int = 0):
    nodes = [(1120, 210), (1370, 130), (1600, 280), (1250, 480), (1510, 560),
             (1770, 440), (1110, 760), (1450, 850), (1710, 760)]
    edges = [(0, 1), (1, 2), (0, 3), (3, 4), (4, 5), (2, 5), (3, 6), (6, 7), (7, 8), (4, 7)]
    for a, b in edges:
        draw.line((*nodes[a], *nodes[b]), fill="#24445d", width=3)
    for index, (x, y) in enumerate(nodes):
        color = "#f4bd55" if (index + offset) % 3 == 0 else "#4bbbd0"
        r = 9 + (index % 3) * 3
        draw.ellipse((x-r, y-r, x+r, y+r), fill=color)


def _draw_book(draw: ImageDraw.ImageDraw, x: int, y: int, scale: float = 1.0):
    # A clean open-book silhouette built from two page planes and a central spine.
    points_left = [(x, y), (x + 180*scale, y - 38*scale),
                   (x + 180*scale, y + 210*scale), (x, y + 250*scale)]
    points_right = [(x + 190*scale, y - 38*scale), (x + 370*scale, y),
                    (x + 370*scale, y + 250*scale), (x + 190*scale, y + 210*scale)]
    draw.polygon(points_left, fill="#132c40", outline="#d5a64b")
    draw.polygon(points_right, fill="#19394d", outline="#d5a64b")
    draw.line((x + 188*scale, y - 35*scale, x + 188*scale, y + 212*scale),
              fill="#f2c46b", width=max(3, int(5*scale)))
    for row in range(5):
        yy = y + (35 + row*34)*scale
        draw.line((x + 32*scale, yy, x + 150*scale, yy - 24*scale), fill="#5b8092", width=3)
        draw.line((x + 225*scale, yy - 24*scale, x + 338*scale, yy), fill="#5b8092", width=3)


def _make_intro_frame(root: Path, path: Path):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#07111c")
    draw = ImageDraw.Draw(image)
    # Layered editorial grid and restrained financial-network motif.
    for x in range(0, WIDTH, 96):
        draw.line((x, 0, x, HEIGHT), fill="#102435", width=1)
    for y in range(0, HEIGHT, 96):
        draw.line((0, y, WIDTH, y), fill="#102435", width=1)
    _draw_network(draw)
    draw.rounded_rectangle((72, 66, WIDTH-72, HEIGHT-66), radius=34,
                           outline="#35546a", width=3)
    draw.rectangle((112, 190, 126, 750), fill="#e7b65a")
    _draw_book(draw, 260, 360, 1.22)
    draw.text((250, 175), "幣看深潛  /  BOOK DEEP DIVE", font=_font(root, 32), fill="#75cbd8")
    draw.text((250, 700), "好書拆解室", font=_font(root, 96), fill="#f5f2e9",
              stroke_width=1, stroke_fill="#07111c")
    draw.text((258, 825), "從一本書，看懂加密世界與金融秩序", font=_font(root, 38), fill="#e7b65a")
    _mascot(image, root / "cat_single.png", (1450, 715), 250, "#e7b65a")
    _mascot(image, root / "dog_single.png", (1710, 715), 250, "#5cc4d2")
    draw.text((1330, 875), "以太喵", font=_font(root, 30), fill="#f5f2e9")
    draw.text((1590, 875), "比特汪", font=_font(root, 30), fill="#f5f2e9")
    image.save(path, quality=95)


def _make_outro_frame(root: Path, path: Path):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#08131e")
    draw = ImageDraw.Draw(image)
    _draw_network(draw, offset=1)
    draw.rounded_rectangle((72, 66, WIDTH-72, HEIGHT-66), radius=34,
                           outline="#35546a", width=3)
    draw.text((150, 150), "BOOK DEEP DIVE  /  好書拆解室", font=_font(root, 32), fill="#75cbd8")
    _draw_book(draw, 210, 390, 1.35)
    draw.text((210, 790), "把一本書，讀成一張世界地圖", font=_font(root, 48), fill="#f5f2e9")
    draw.text((210, 875), "訂閱《幣看深潛》｜和以太喵、比特汪繼續深讀", font=_font(root, 30), fill="#e7b65a")
    _mascot(image, root / "cat_single.png", (1420, 600), 280, "#e7b65a")
    _mascot(image, root / "dog_single.png", (1715, 600), 280, "#5cc4d2")
    draw.text((1300, 800), "以太喵", font=_font(root, 30), fill="#f5f2e9")
    draw.text((1595, 800), "比特汪", font=_font(root, 30), fill="#f5f2e9")
    image.save(path, quality=95)


def _render_still(image_path: Path, output_path: Path, duration: float, ffmpeg: str = "ffmpeg"):
    frames = int(round(duration * FPS))
    zoom = (
        f"zoompan=z='min(zoom+0.00022,1.012)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={WIDTH}x{HEIGHT}:fps={FPS},"
        f"drawbox=x='-iw*0.18+(iw*1.18)*t/{duration:.4f}':y=0:"
        f"w='iw*0.13':h=ih:color=0x4bbbd0@0.08:t=fill,"
        f"fade=t=in:st=0:d=0.7,fade=t=out:st={max(0.0, duration-0.8):.3f}:d=0.8,"
        "format=yuv420p"
    )
    subprocess.run([
        ffmpeg, "-y", "-loop", "1", "-framerate", str(FPS), "-i", str(image_path),
        "-frames:v", str(frames), "-vf", zoom, "-an", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output_path),
    ], check=True)


def _mux_music(video_path: Path, music_path: Path, output_path: Path, ffmpeg: str = "ffmpeg"):
    subprocess.run([
        ffmpeg, "-y", "-i", str(video_path), "-i", str(music_path),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "96k",
        "-t", f"{float(_probe_media(video_path)['format']['duration']):.3f}",
        "-movflags", "+faststart", str(output_path),
    ], check=True)


def _prepare_matching_outro_music(root: Path, branding: Path, ffmpeg: str = "ffmpeg") -> Path:
    # Mirrors media.tts.create_outro_audio(): same source preference, volume,
    # fade-in/out, sample rate, mono channel and 64 kbps MP3 settings.
    source = next((path for path in (root / "outro.mp3", root / "info.mp3") if path.is_file()), None)
    if source is None:
        raise FileNotFoundError("Book Deep Dive 片尾缺少 Mini Story 共用 outro.mp3／info.mp3")
    music = branding / "book_deep_dive_outro_music.mp3"
    pause = branding / "book_deep_dive_outro_pause.mp3"
    combined = branding / "book_deep_dive_outro_audio.mp3"
    fade_duration = min(2.0, OUTRO_MUSIC_SECONDS)
    fade_start = max(0.0, OUTRO_MUSIC_SECONDS - fade_duration)
    audio_filter = (
        f"volume=0.35,apad=whole_dur={OUTRO_MUSIC_SECONDS:g},"
        "afade=t=in:st=0:d=1,"
        f"afade=t=out:st={fade_start:g}:d={fade_duration:g}"
    )
    subprocess.run([
        ffmpeg, "-y", "-i", str(source), "-t", f"{OUTRO_MUSIC_SECONDS:g}",
        "-af", audio_filter, "-ar", "24000", "-ac", "1",
        "-c:a", "libmp3lame", "-b:a", "64k", str(music),
    ], check=True)
    subprocess.run([
        ffmpeg, "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
        "-t", f"{OUTRO_PAUSE_SECONDS:g}", "-ar", "24000", "-ac", "1",
        "-c:a", "libmp3lame", "-b:a", "64k", str(pause),
    ], check=True)
    listing = branding / "book_deep_dive_outro_audio.txt"
    listing.write_text(
        f"file '{pause.as_posix()}'\nfile '{music.as_posix()}'\n",
        encoding="utf-8",
    )
    subprocess.run([
        ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
        "-c", "copy", str(combined),
    ], check=True)
    return combined


def render_brand_assets(workspace: Path) -> dict:
    root = workspace.resolve()
    branding = root / "assets" / "branding"
    branding.mkdir(parents=True, exist_ok=True)
    required_hosts = (root / "cat_single.png", root / "dog_single.png")
    missing_hosts = [path.name for path in required_hosts if not path.is_file()]
    if missing_hosts:
        raise FileNotFoundError(
            "Book Deep Dive 固定品牌片頭片尾缺少雙主持人素材：" + "、".join(missing_hosts)
        )
    intro_source = root / "info.mp3"
    outro_source = root / "outro.mp3"
    if not intro_source.is_file() or not (outro_source.is_file() or intro_source.is_file()):
        raise FileNotFoundError("Book Deep Dive 固定品牌影音缺少 Mini Story 共用 info.mp3／outro.mp3")

    intro_frame = branding / "book_deep_dive_intro_frame.png"
    outro_frame = branding / "book_deep_dive_outro_frame.png"
    intro = branding / "book_deep_dive_intro.mp4"
    outro = branding / "book_deep_dive_outro.mp4"
    intro_music = branding / "book_deep_dive_intro_music.mp3"
    from media.branding import prepare_intro_audio
    prepare_intro_audio(
        str(intro_source), str(intro_music),
        target_duration=INTRO_SECONDS, fade_duration=0.8,
        sample_rate=24000, channels=1, bitrate="64k", loop_source=True,
    )
    outro_audio = _prepare_matching_outro_music(root, branding)

    _make_intro_frame(root, intro_frame)
    _make_outro_frame(root, outro_frame)
    with tempfile.TemporaryDirectory(prefix="book-deep-dive-brand-") as temp:
        silent_intro = Path(temp) / "intro_silent.mp4"
        silent_outro = Path(temp) / "outro_silent.mp4"
        _render_still(intro_frame, silent_intro, INTRO_SECONDS)
        _render_still(outro_frame, silent_outro, OUTRO_SECONDS)
        _mux_music(silent_intro, intro_music, intro)
        _mux_music(silent_outro, outro_audio, outro)

    return {
        "intro": str(intro), "outro": str(outro),
        "intro_seconds": INTRO_SECONDS, "outro_seconds": OUTRO_SECONDS,
        "intro_music_source": "info.mp3 processed with Mini Story prepare_intro_audio settings",
        "outro_music_source": "outro.mp3 processed with Mini Story create_outro_audio settings",
        "audio_policy": "both standalone MP4 assets contain the matching Mini Story music; final episode keeps only the original mixed audio stream",
    }


def _probe_media(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout)


def _stream_duration(stream: dict, fallback: float) -> float:
    value = stream.get("duration")
    return float(value) if value not in (None, "N/A", "") else fallback


def apply_brand_assets(workspace: Path, main_video: Path) -> dict:
    """Replace the visual bookends while stream-copying the original Mini Story audio."""
    workspace = workspace.resolve()
    main_video = main_video.resolve()
    if not main_video.is_file() or main_video.stat().st_size <= 0:
        raise FileNotFoundError(f"找不到 Book Deep Dive 主片：{main_video}")

    source_probe = _probe_media(main_video)
    source_format = source_probe.get("format") or {}
    source_streams = source_probe.get("streams") or []
    video_streams = [item for item in source_streams if item.get("codec_type") == "video"]
    audio_streams = [item for item in source_streams if item.get("codec_type") == "audio"]
    if not video_streams:
        raise RuntimeError("Book Deep Dive 原始主片缺少影像串流，禁止套用品牌片頭片尾。")
    if not audio_streams:
        raise RuntimeError("Book Deep Dive 原始主片缺少音訊串流；無法確認 Mini Story 主題音樂，禁止輸出。")

    total = float(source_format.get("duration") or 0)
    if total <= INTRO_SECONDS + OUTRO_SECONDS + 1:
        raise RuntimeError(f"Book Deep Dive 成片太短，無法置換品牌片頭片尾：{total:.2f}s")
    source_audio_duration = _stream_duration(audio_streams[0], total)
    if abs(source_audio_duration - total) > 0.75:
        raise RuntimeError(
            f"原始音訊長度 {source_audio_duration:.2f}s 與主片 {total:.2f}s 差距過大；"
            "為避免片尾音樂或旁白被截斷，停止合成。"
        )

    assets = render_brand_assets(workspace)
    for key, expected in (("intro", INTRO_SECONDS), ("outro", OUTRO_SECONDS)):
        asset_path = Path(assets[key])
        if not asset_path.is_file() or asset_path.stat().st_size <= 0:
            raise RuntimeError(f"Book Deep Dive 固定品牌素材未產生：{key}")
        asset_probe = _probe_media(asset_path)
        asset_format = asset_probe.get("format") or {}
        asset_video = next(
            (item for item in asset_probe.get("streams", []) if item.get("codec_type") == "video"),
            None,
        )
        actual = float(asset_format.get("duration") or 0)
        if asset_video is None or not any(item.get("codec_type") == "audio" for item in asset_probe.get("streams", [])) or abs(actual - expected) > 0.15:
            raise RuntimeError(
                f"Book Deep Dive {key} 素材規格錯誤（必須含音樂音軌）：預期 {expected:.2f}s，實際 {actual:.2f}s"
            )

    middle_start = INTRO_SECONDS
    middle_end = total - OUTRO_SECONDS
    temporary = main_video.with_name(main_video.stem + ".book-branding.tmp.mp4")
    subprocess.run([
        "ffmpeg", "-y", "-i", str(main_video),
        "-i", assets["intro"], "-i", assets["outro"],
        "-filter_complex",
        (f"[1:v]fps={FPS},scale={WIDTH}:{HEIGHT},setsar=1,setpts=PTS-STARTPTS[intro];"
         f"[0:v]fps={FPS},trim=start={middle_start:.3f}:end={middle_end:.3f},setpts=PTS-STARTPTS[middle];"
         f"[2:v]fps={FPS},scale={WIDTH}:{HEIGHT},setsar=1,setpts=PTS-STARTPTS[outro];"
         "[intro][middle][outro]concat=n=3:v=1:a=0[video]"),
        "-map", "[video]", "-map", "0:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
        str(temporary),
    ], check=True)

    output_probe = _probe_media(temporary)
    output_format = output_probe.get("format") or {}
    output_streams = output_probe.get("streams") or []
    output_video = next((item for item in output_streams if item.get("codec_type") == "video"), None)
    output_audio = next((item for item in output_streams if item.get("codec_type") == "audio"), None)
    output_duration = float(output_format.get("duration") or 0)
    output_audio_duration = _stream_duration(output_audio or {}, output_duration)
    if output_video is None or output_audio is None:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("品牌片頭片尾合成後缺少影像或原始音訊串流。")
    if output_audio.get("codec_name") != audio_streams[0].get("codec_name"):
        temporary.unlink(missing_ok=True)
        raise RuntimeError("品牌合成意外改變音訊編碼；原始 Mini Story 音訊必須以 stream copy 保留。")
    if abs(output_audio_duration - source_audio_duration) > 0.15:
        temporary.unlink(missing_ok=True)
        raise RuntimeError(
            f"品牌合成前後音訊長度不一致：{source_audio_duration:.3f}s → "
            f"{output_audio_duration:.3f}s，拒絕交付。"
        )
    if abs(output_duration - total) > 0.75:
        temporary.unlink(missing_ok=True)
        raise RuntimeError(
            f"品牌合成前後影片長度差異過大：{total:.3f}s → {output_duration:.3f}s。"
        )

    temporary.replace(main_video)
    branding = workspace / "assets" / "branding"
    output_dir = main_video.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    for name in (
        "book_deep_dive_intro.mp4", "book_deep_dive_outro.mp4",
        "book_deep_dive_intro_frame.png", "book_deep_dive_outro_frame.png",
    ):
        shutil.copy2(branding / name, output_dir / name)

    return {
        "status": "passed",
        "intro_seconds": INTRO_SECONDS,
        "outro_seconds": OUTRO_SECONDS,
        "audio_preserved": True,
        "audio_codec": audio_streams[0].get("codec_name"),
        "source_audio_seconds": round(source_audio_duration, 3),
        "output_audio_seconds": round(output_audio_duration, 3),
        "source_video_seconds": round(total, 3),
        "output_video_seconds": round(output_duration, 3),
        "audio_policy": "standalone intro/outro MP4s include Mini Story-matched music; final episode copies original mixed audio only, never mixes the MP4 music a second time",
        "music_source": "info.mp3 intro and outro.mp3 outro processed with the same Mini Story audio filters; final video retains its original mixed audio stream",
        "assets": ["book_deep_dive_intro.mp4", "book_deep_dive_outro.mp4"],
    }
