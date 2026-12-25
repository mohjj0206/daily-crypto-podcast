"""比特幣新手10堂課專屬固定片頭／片尾（Mo 2026-12-18）。

新手課程只借用好書深潛版型，不是好書分享，因此片頭片尾獨立設計：
暖橘階梯＋比特幣金幣一步步往上（新手爬階梯），以太喵陪學，
無書本／深潛意象。片尾複習＋留言邀請，不預告下一堂。
音樂沿用品牌鎖定（info.mp3／outro.mp3 同一處理），長度與好書一致，
確保置換視覺書擋時原始音軌不位移。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from media.branding import LONGFORM_INTRO_SECONDS

INTRO_SECONDS = LONGFORM_INTRO_SECONDS
OUTRO_SECONDS = 12.0
OUTRO_PAUSE_SECONDS = 1.5
OUTRO_MUSIC_SECONDS = OUTRO_SECONDS - OUTRO_PAUSE_SECONDS
FPS = 30
WIDTH = 1920
HEIGHT = 1080
SERIES_NAME = "比特幣新手10堂課"


def _font(root: Path, size: int):
    import media_engine
    return ImageFont.truetype(media_engine.get_system_font_path(), size)


def _mascot(canvas: Image.Image, path: Path, center: tuple[int, int], size: int, ring: str):
    if not path.is_file():
        return
    with Image.open(path) as source:
        avatar = ImageOps.fit(source.convert("RGBA"), (size, size), centering=(0.5, 0.42))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((2, 2, size - 3, size - 3), fill=255)
    avatar.putalpha(mask)
    x, y = center[0] - size // 2, center[1] - size // 2
    canvas.paste(avatar, (x, y), avatar)
    ImageDraw.Draw(canvas).ellipse(
        (x - 8, y - 8, x + size + 8, y + size + 8), outline=ring, width=8
    )


def _draw_steps(draw: ImageDraw.ImageDraw, root: Path):
    for i in range(5):
        x = 180 + i * 300
        y = 880 - i * 110
        draw.rounded_rectangle(
            (x, y, x + 340, y + 46), radius=18,
            fill="#f2994a" if i % 2 == 0 else "#f7b267",
        )
        cx, cy, r = x + 170, y - 78, 58
        draw.ellipse((cx - r, cy - r, cx + r, cy + r),
                     fill="#f7931a", outline="#ffd28a", width=6)
        # Bitcoin symbol drawn by hand: letter B with two vertical strokes
        # (the ₿ glyph is missing from the CJK font and renders as tofu).
        draw.text((cx, cy + 2), "B", font=_font(root, 68),
                  fill="#fff7e8", anchor="mm")
        for dx in (-10, 10):
            draw.line((cx + dx, cy - 40, cx + dx, cy + 40),
                      fill="#fff7e8", width=5)


def _background(root: Path):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#fff6ea")
    draw = ImageDraw.Draw(image)
    for x in range(0, WIDTH, 120):
        draw.line((x, 0, x, HEIGHT), fill="#fdebd2", width=2)
    for y in range(0, HEIGHT, 120):
        draw.line((0, y, WIDTH, y), fill="#fdebd2", width=2)
    draw.rounded_rectangle((64, 56, WIDTH - 64, HEIGHT - 56), radius=40,
                           outline="#f2994a", width=5)
    _draw_steps(draw, root)
    return image, draw


def _make_intro_frame(root: Path, path: Path):
    image, draw = _background(root)
    draw.text((150, 130), "幣圈報報  ·  新手教室", font=_font(root, 38), fill="#b85c14")
    draw.text((145, 205), SERIES_NAME, font=_font(root, 118), fill="#3a2a18")
    draw.text((152, 360), "從零開始，一步一步學會比特幣",
              font=_font(root, 46), fill="#8a5a2b")
    _mascot(image, root / "cat_single.png", (1620, 300), 330, "#f2994a")
    draw.text((1620, 505), "以太喵陪你慢慢學", font=_font(root, 34),
              fill="#8a5a2b", anchor="ma")
    image.save(path, quality=95)


def _make_outro_frame(root: Path, path: Path):
    image, draw = _background(root)
    draw.text((150, 130), SERIES_NAME, font=_font(root, 40), fill="#b85c14")
    draw.text((145, 200), "今天這一堂，先學到這裡", font=_font(root, 96), fill="#3a2a18")
    draw.text((152, 340), "有問題就留言問喵，不怕問錯",
              font=_font(root, 46), fill="#8a5a2b")
    draw.text((152, 420), "訂閱《幣圈報報》｜慢慢學，學得會",
              font=_font(root, 40), fill="#b85c14")
    _mascot(image, root / "cat_single.png", (1620, 300), 330, "#f2994a")
    draw.text((1620, 505), "以太喵", font=_font(root, 34),
              fill="#8a5a2b", anchor="ma")
    image.save(path, quality=95)


def _render_still(image_path: Path, output_path: Path, duration: float):
    frames = int(round(duration * FPS))
    zoom = (
        "zoompan=z='min(zoom+0.00022,1.012)':"
        "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={WIDTH}x{HEIGHT}:fps={FPS},"
        f"fade=t=in:st=0:d=0.7,fade=t=out:st={max(0.0, duration - 0.8):.3f}:d=0.8,"
        "format=yuv420p"
    )
    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-framerate", str(FPS), "-i", str(image_path),
        "-frames:v", str(frames), "-vf", zoom, "-an", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output_path),
    ], check=True)


def _probe_media(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout)


def _mux_music(video_path: Path, music_path: Path, output_path: Path):
    subprocess.run([
        "ffmpeg", "-y", "-i", str(video_path), "-i", str(music_path),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "96k",
        "-t", f"{float(_probe_media(video_path)['format']['duration']):.3f}",
        "-movflags", "+faststart", str(output_path),
    ], check=True)


def _prepare_outro_music(root: Path, branding: Path) -> Path:
    # Same source, volume, fades and encoding as the book outro music.
    source = next((p for p in (root / "outro.mp3", root / "info.mp3")
                   if p.is_file()), None)
    if source is None:
        raise FileNotFoundError("新手課程片尾缺少共用 outro.mp3／info.mp3")
    music = branding / "beginner_course_outro_music.mp3"
    pause = branding / "beginner_course_outro_pause.mp3"
    combined = branding / "beginner_course_outro_audio.mp3"
    fade_duration = min(2.0, OUTRO_MUSIC_SECONDS)
    fade_start = max(0.0, OUTRO_MUSIC_SECONDS - fade_duration)
    audio_filter = (
        f"volume=0.35,apad=whole_dur={OUTRO_MUSIC_SECONDS:g},"
        "afade=t=in:st=0:d=1,"
        f"afade=t=out:st={fade_start:g}:d={fade_duration:g}"
    )
    subprocess.run([
        "ffmpeg", "-y", "-i", str(source), "-t", f"{OUTRO_MUSIC_SECONDS:g}",
        "-af", audio_filter, "-ar", "24000", "-ac", "1",
        "-c:a", "libmp3lame", "-b:a", "64k", str(music),
    ], check=True)
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
        "-t", f"{OUTRO_PAUSE_SECONDS:g}", "-ar", "24000", "-ac", "1",
        "-c:a", "libmp3lame", "-b:a", "64k", str(pause),
    ], check=True)
    listing = branding / "beginner_course_outro_audio.txt"
    listing.write_text(
        f"file '{pause.as_posix()}'\nfile '{music.as_posix()}'\n",
        encoding="utf-8",
    )
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
        "-c", "copy", str(combined),
    ], check=True)
    return combined


def render_beginner_brand_assets(workspace: Path) -> dict:
    root = workspace.resolve()
    branding = root / "assets" / "branding"
    branding.mkdir(parents=True, exist_ok=True)
    if not (root / "cat_single.png").is_file():
        raise FileNotFoundError("新手課程片頭片尾缺少以太喵素材：cat_single.png")
    intro_source = root / "info.mp3"
    if not intro_source.is_file():
        raise FileNotFoundError("新手課程片頭缺少共用 info.mp3")

    intro_frame = branding / "beginner_course_intro_frame.png"
    outro_frame = branding / "beginner_course_outro_frame.png"
    intro = branding / "beginner_course_intro.mp4"
    outro = branding / "beginner_course_outro.mp4"
    intro_music = branding / "beginner_course_intro_music.mp3"
    from media.branding import prepare_intro_audio
    prepare_intro_audio(
        str(intro_source), str(intro_music),
        target_duration=INTRO_SECONDS, fade_duration=0.8,
        sample_rate=24000, channels=1, bitrate="64k", loop_source=True,
    )
    outro_audio = _prepare_outro_music(root, branding)
    _make_intro_frame(root, intro_frame)
    _make_outro_frame(root, outro_frame)
    with tempfile.TemporaryDirectory(prefix="beginner-course-brand-") as temp:
        silent_intro = Path(temp) / "intro_silent.mp4"
        silent_outro = Path(temp) / "outro_silent.mp4"
        _render_still(intro_frame, silent_intro, INTRO_SECONDS)
        _render_still(outro_frame, silent_outro, OUTRO_SECONDS)
        _mux_music(silent_intro, intro_music, intro)
        _mux_music(silent_outro, outro_audio, outro)
    return {
        "series": "beginner_course",
        "intro": str(intro), "outro": str(outro),
        "intro_seconds": INTRO_SECONDS, "outro_seconds": OUTRO_SECONDS,
        "audio_policy": "standalone intro/outro MP4s contain the shared brand "
                        "music; final episode keeps only the original mixed "
                        "audio stream",
    }


def _stream_duration(stream: dict, fallback: float) -> float:
    value = stream.get("duration")
    return float(value) if value not in (None, "N/A", "") else fallback


def apply_beginner_brand_assets(workspace: Path, main_video: Path) -> dict:
    """Replace visual bookends with beginner-course branding, audio copied."""
    workspace = workspace.resolve()
    main_video = main_video.resolve()
    if not main_video.is_file() or main_video.stat().st_size <= 0:
        raise FileNotFoundError(f"找不到新手課程主片：{main_video}")
    source_probe = _probe_media(main_video)
    source_streams = source_probe.get("streams") or []
    video_streams = [s for s in source_streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in source_streams if s.get("codec_type") == "audio"]
    if not video_streams:
        raise RuntimeError("新手課程原始主片缺少影像串流，禁止套用片頭片尾。")
    if not audio_streams:
        raise RuntimeError("新手課程原始主片缺少音訊串流，禁止套用片頭片尾。")
    total = float((source_probe.get("format") or {}).get("duration") or 0)
    if total <= INTRO_SECONDS + OUTRO_SECONDS + 1:
        raise RuntimeError(f"新手課程成片太短，無法置換片頭片尾：{total:.2f}s")
    source_audio_duration = _stream_duration(audio_streams[0], total)
    if abs(source_audio_duration - total) > 0.75:
        raise RuntimeError(
            f"原始音訊長度 {source_audio_duration:.2f}s 與主片 {total:.2f}s "
            "差距過大；為避免截斷，停止合成。"
        )

    assets = render_beginner_brand_assets(workspace)
    for key, expected in (("intro", INTRO_SECONDS), ("outro", OUTRO_SECONDS)):
        asset_path = Path(assets[key])
        if not asset_path.is_file() or asset_path.stat().st_size <= 0:
            raise RuntimeError(f"新手課程固定片頭片尾素材未產生：{key}")
        asset_probe = _probe_media(asset_path)
        actual = float((asset_probe.get("format") or {}).get("duration") or 0)
        has_audio = any(s.get("codec_type") == "audio"
                        for s in asset_probe.get("streams", []))
        if not has_audio or abs(actual - expected) > 0.15:
            raise RuntimeError(
                f"新手課程 {key} 素材規格錯誤（必須含音樂音軌）："
                f"預期 {expected:.2f}s，實際 {actual:.2f}s"
            )

    middle_start = INTRO_SECONDS
    middle_end = total - OUTRO_SECONDS
    temporary = main_video.with_name(main_video.stem + ".beginner-branding.tmp.mp4")
    subprocess.run([
        "ffmpeg", "-y", "-i", str(main_video),
        "-i", assets["intro"], "-i", assets["outro"],
        "-filter_complex",
        (f"[1:v]fps={FPS},scale={WIDTH}:{HEIGHT},setsar=1,setpts=PTS-STARTPTS[intro];"
         f"[0:v]fps={FPS},trim=start={middle_start:.3f}:end={middle_end:.3f},"
         "setpts=PTS-STARTPTS[middle];"
         f"[2:v]fps={FPS},scale={WIDTH}:{HEIGHT},setsar=1,setpts=PTS-STARTPTS[outro];"
         "[intro][middle][outro]concat=n=3:v=1:a=0[video]"),
        "-map", "[video]", "-map", "0:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
        str(temporary),
    ], check=True)

    output_probe = _probe_media(temporary)
    output_streams = output_probe.get("streams") or []
    output_video = next((s for s in output_streams
                         if s.get("codec_type") == "video"), None)
    output_audio = next((s for s in output_streams
                         if s.get("codec_type") == "audio"), None)
    output_duration = float((output_probe.get("format") or {}).get("duration") or 0)
    output_audio_duration = _stream_duration(output_audio or {}, output_duration)
    if output_video is None or output_audio is None:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("新手課程片頭片尾合成後缺少影像或原始音訊串流。")
    if output_audio.get("codec_name") != audio_streams[0].get("codec_name"):
        temporary.unlink(missing_ok=True)
        raise RuntimeError("品牌合成意外改變音訊編碼；原始音訊必須 stream copy。")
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
        "beginner_course_intro.mp4", "beginner_course_outro.mp4",
        "beginner_course_intro_frame.png", "beginner_course_outro_frame.png",
    ):
        shutil.copy2(branding / name, output_dir / name)
    return {
        "status": "passed",
        "series": "beginner_course",
        "intro_seconds": INTRO_SECONDS,
        "outro_seconds": OUTRO_SECONDS,
        "audio_preserved": True,
        "audio_codec": audio_streams[0].get("codec_name"),
        "source_audio_seconds": round(source_audio_duration, 3),
        "output_audio_seconds": round(output_audio_duration, 3),
        "source_video_seconds": round(total, 3),
        "output_video_seconds": round(output_duration, 3),
        "assets": ["beginner_course_intro.mp4", "beginner_course_outro.mp4"],
    }
