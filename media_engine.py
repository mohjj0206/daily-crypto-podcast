import os
import re
import json
import time
import base64
import html
import io
import tempfile
import subprocess
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw, ImageFont
from opencc import OpenCC
from playwright.sync_api import sync_playwright

from media.audio import (
    _ambient_pad_samples,
    _chime_samples,
    _write_pcm_wav,
    ensure_broadcast_audio,
    mix_voice_with_bed,
)

from media.timeline import (
    calculate_slide_durations,
    compute_slide_reveal_timestamps,
    extract_dialogues_and_slide_anchors as _extract_dialogues_and_slide_anchors,
)

from media.tts import (
    TTS_SSML_BYTE_LIMIT,
    _ssml_document as _tts_ssml_document,
    _split_tts_text as _tts_split_tts_text,
    synth_audio_segment as _tts_synth_audio_segment,
    create_outro_audio as _tts_create_outro_audio,
)

from media.subtitles import (
    SHORT_SUBTITLE_MAX_WIDTH,
    SHORT_SUBTITLE_SHRINK_LIMIT,
    SHORT_SUBTITLE_SHRINK_PERCENT,
    SHORT_SUBTITLE_SENTENCE_END,
    SHORT_SUBTITLE_BREAKS,
    SHORT_SUBTITLE_CONNECTORS,
    SHORT_SUBTITLE_EDGE_PUNCTUATION,
    _resolve_reveal_timestamps,
    fmt_ass_t,
    highlight_key_numbers,
    short_subtitle_visual_width,
    split_short_subtitle_text,
    wrap_by_width,
)

import presentation
import script_writer
import broll_engine


# ── 常數定義 ──────────────────────────────────────────

MAIN_VIDEO_WIDTH = 1920
MAIN_VIDEO_HEIGHT = 1080
MAIN_DESIGN_WIDTH = 1920
MAIN_DESIGN_HEIGHT = 1080
MAIN_OUTPUT_SCALE = 1
VIDEO_FPS = 30
VIDEO_CRF = "18"

SHORT_VIDEO_WIDTH = 1080
SHORT_VIDEO_HEIGHT = 1920
SHORT_DESIGN_WIDTH = 720
SHORT_DESIGN_HEIGHT = 1280
SHORT_OUTPUT_SCALE = 1.5

kw_pat = r'(\$[\d,.]+|\b\d+(?:,\d+)*(?:\.\d+)?%?\b|比特幣|以太幣|以太坊|BTC|ETH|SOL|XRP|ADA|ZEC|RSI|均線|恐慌與貪婪指數|超賣|超買|支撐|壓力|風險提醒|投資建議)'
punct_pat = r'[，。！？、；：「」『』（）【】《》—…!?;:\(\)\[\]]+|(?<!\d)[,\.](?!\d)'

def get_system_font_path():
    font_paths = (
        r"C:\Windows\Fonts\msjh.ttc",
        r"C:\Windows\Fonts\mingliu.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    )
    font_path = next((path for path in font_paths if os.path.isfile(path)), None)
    if font_path is None:
        raise RuntimeError("No supported font found.")
    return font_path


# ── 投影片時間與對話提取（相容介面） ──────────────────────────────


def extract_dialogues_and_slide_anchors(script, slide_count):
    return _extract_dialogues_and_slide_anchors(
        script,
        slide_count,
        normalize_dialogue=script_writer.normalize_long_term_terms,
    )


# ── Google TTS 語音合成（相容介面） ──────────────────────────────────────────



def _ssml_document(text):
    return _tts_ssml_document(text, presentation.build_ssml_inner)


def _split_tts_text(text):
    return _tts_split_tts_text(text, presentation.build_ssml_inner)


def synth_audio_segment(item, file_prefix):
    return _tts_synth_audio_segment(
        item,
        file_prefix,
        script_writer.normalize_long_term_terms,
        presentation.display_text,
        presentation.pronounce_for_tts,
        presentation.build_ssml_inner,
    )


def create_outro_audio(outro_duration, outro_pause):
    return _tts_create_outro_audio(outro_duration, outro_pause)


# ── ASS 字幕格式與斷句 ──────────────────────────────────────────

from media.slide_renderer import render_animated_slide as _render_animated_slide_impl


def render_animated_slide(idx, slide_data, dur_sec, out_mp4, browser, reveal_timestamps=None):
    return _render_animated_slide_impl(
        idx, slide_data, dur_sec, out_mp4, browser, reveal_timestamps,
        script_writer=script_writer,
        presentation=presentation,
        main_design_width=MAIN_DESIGN_WIDTH,
        main_design_height=MAIN_DESIGN_HEIGHT,
        main_output_scale=MAIN_OUTPUT_SCALE,
        main_video_width=MAIN_VIDEO_WIDTH,
        main_video_height=MAIN_VIDEO_HEIGHT,
        video_fps=VIDEO_FPS,
        video_crf=VIDEO_CRF,
        highlight_key_numbers=highlight_key_numbers,
        resolve_reveal_timestamps=_resolve_reveal_timestamps,
    )


# ── 主題圖片、片頭片尾與頭像 ──────────────────────────────────────────

from media.topic_art import generate_topic_icon as _generate_topic_icon_impl


def generate_topic_icon(topic_summary, coin_code):
    return _generate_topic_icon_impl(
        topic_summary, coin_code, script_writer, get_system_font_path
    )


from media.branding import (
    create_outro_frame as _create_outro_frame_impl,
    create_outro_video as _create_outro_video_impl,
)


def create_outro_frame():
    return _create_outro_frame_impl(
        MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT, get_system_font_path, wrap_by_width
    )


def create_outro_video(outro_duration):
    return _create_outro_video_impl(
        outro_duration, MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT, VIDEO_FPS, VIDEO_CRF
    )


from media.avatars import create_speaker_avatars


from media.thumbnails import (
    split_thumb_title,
    _cjk_chars,
    _fit_cjk_hook,
    _daily_thumb_hook,
    _draw_impact_thumb as _draw_impact_thumb_impl,
)


def _draw_impact_thumb(image, hook, badges, avatar_box):
    return _draw_impact_thumb_impl(
        image, hook, badges, avatar_box, get_system_font_path
    )


# ── 主片 1080p 影音合成 ──────────────────────────────────────────

from media.main_renderer import render_main_video as _render_main_video_impl


def render_main_video(sdata, mdata, dca_data, chart_paths, config):
    return _render_main_video_impl(
        sdata, mdata, dca_data, chart_paths, config,
        dependencies={
            "Image": Image,
            "ImageDraw": ImageDraw,
            "ImageFont": ImageFont,
            "OpenCC": OpenCC,
            "ThreadPoolExecutor": ThreadPoolExecutor,
            "sync_playwright": sync_playwright,
            "MAIN_VIDEO_WIDTH": MAIN_VIDEO_WIDTH,
            "MAIN_VIDEO_HEIGHT": MAIN_VIDEO_HEIGHT,
            "VIDEO_FPS": VIDEO_FPS,
            "VIDEO_CRF": VIDEO_CRF,
            "kw_pat": kw_pat,
            "punct_pat": punct_pat,
            "_daily_thumb_hook": _daily_thumb_hook,
            "_draw_impact_thumb": _draw_impact_thumb,
            "broll_engine": broll_engine,
            "calculate_slide_durations": calculate_slide_durations,
            "compute_slide_reveal_timestamps": compute_slide_reveal_timestamps,
            "create_outro_audio": create_outro_audio,
            "create_outro_frame": create_outro_frame,
            "create_outro_video": create_outro_video,
            "create_speaker_avatars": create_speaker_avatars,
            "extract_dialogues_and_slide_anchors": extract_dialogues_and_slide_anchors,
            "fmt_ass_t": fmt_ass_t,
            "get_system_font_path": get_system_font_path,
            "mix_voice_with_bed": mix_voice_with_bed,
            "presentation": presentation,
            "render_animated_slide": render_animated_slide,
            "script_writer": script_writer,
            "synth_audio_segment": synth_audio_segment,
        },
    )


def render_short_video(sdata, mdata, config):
    return _render_short_video_impl(
        sdata, mdata, config,
        script_writer=script_writer,
        presentation=presentation,
        broll_engine=broll_engine,
        synth_audio_segment=synth_audio_segment,
        split_short_subtitle_text=split_short_subtitle_text,
        short_subtitle_visual_width=short_subtitle_visual_width,
        highlight_key_numbers=highlight_key_numbers,
        fmt_ass_t=fmt_ass_t,
        keyword_pattern=kw_pat,
        short_video_width=SHORT_VIDEO_WIDTH,
        short_video_height=SHORT_VIDEO_HEIGHT,
        short_design_width=SHORT_DESIGN_WIDTH,
        short_design_height=SHORT_DESIGN_HEIGHT,
        short_output_scale=SHORT_OUTPUT_SCALE,
        video_fps=VIDEO_FPS,
        video_crf=VIDEO_CRF,
    )


def _concat_media(list_name, output_name):
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_name, "-c", "copy", output_name],
        check=True,
    )


def _write_tutorial_thumb(tutorial):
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


def _tutorial_intro_and_outro(intro_seconds, outro_seconds, outro_pause):
    create_outro_audio(outro_seconds, outro_pause)
    create_outro_frame()
    create_outro_video(outro_seconds)
    has_intro = os.path.exists("info.mp4") and os.path.exists("info.mp3")
    intro_dur = 0.0
    if not has_intro:
        print("找不到 info.mp4 或 info.mp3，教學片頭改為略過。")
        return intro_dur, has_intro
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", "info.mp3", "-t", f"{intro_seconds:g}",
            "-af", "afade=t=out:st=13.5:d=1.5,apad=whole_dur=15",
            "-ar", "24000", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k",
            "intro_cut.mp3",
        ],
        check=True,
    )
    intro_dur = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", "intro_cut.mp3"]
    ).decode().strip())
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", "info.mp4", "-t", f"{intro_seconds:g}",
            "-vf", f"scale={MAIN_VIDEO_WIDTH}:{MAIN_VIDEO_HEIGHT}:flags=lanczos,fps={VIDEO_FPS},format=yuv420p",
            "-an", "-r", str(VIDEO_FPS), "-c:v", "libx264", "-preset", "medium",
            "-crf", VIDEO_CRF, "-pix_fmt", "yuv420p", "intro.mp4",
        ],
        check=True,
    )
    return intro_dur, has_intro


from media.tutorial_cards import tutorial_card_html as _tutorial_card_html


from media.tutorial_render import record_tutorial_card as _record_tutorial_card_impl


def _record_tutorial_card(browser, index, card, duration, chart_markup, broll_path=None):
    return _record_tutorial_card_impl(
        browser, index, card, duration, chart_markup, broll_path,
        _tutorial_card_html, MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT, VIDEO_FPS, VIDEO_CRF,
    )


def _mux_tutorial_avatars(video_path, audio_path, output_path, speaker_intervals, intro_dur, speech_end):
    talk_videos = {
        "cat": "cat_vtober.mp4" if os.path.exists("cat_vtober.mp4") else None,
        "dog": "dor_vtober.mp4" if os.path.exists("dor_vtober.mp4") else None,
    }
    assets = create_speaker_avatars(talk_videos)
    cat_speaking = "+".join(
        f"between(t,{start:.6f},{end:.6f})" for start, end in speaker_intervals["F"]
    ) or "0"
    dog_speaking = "+".join(
        f"between(t,{start:.6f},{end:.6f})" for start, end in speaker_intervals["M"]
    ) or "0"
    speech_window = f"between(t,{intro_dur:.6f},{speech_end:.6f})"
    command = ["ffmpeg", "-y", "-i", video_path, "-i", audio_path]
    indexes = {}

    def add_input(name, path, is_video=False):
        indexes[name] = len(indexes) + 2
        if is_video:
            command.extend(["-stream_loop", "-1", "-i", path])
        else:
            command.extend(["-loop", "1", "-framerate", str(VIDEO_FPS), "-i", path])

    add_input("cat_idle", assets["cat_idle"])
    add_input("cat_talk", talk_videos["cat"] or assets["cat_speaking"], bool(talk_videos["cat"]))
    add_input("dog_idle", assets["dog_idle"])
    add_input("dog_talk", talk_videos["dog"] or assets["dog_speaking"], bool(talk_videos["dog"]))
    if any(talk_videos.values()):
        add_input("circle_mask", assets["circle_mask"])
    for speaker in ("cat", "dog"):
        if talk_videos[speaker]:
            add_input(f"{speaker}_ring", assets[f"{speaker}_ring"])
    filters = ["[0:v]ass=tutorial_main.ass[v_sub]"]
    active = [speaker for speaker in ("cat", "dog") if talk_videos[speaker]]
    if len(active) == 2:
        filters.append(f"[{indexes['circle_mask']}:v]format=gray,split=2[cat_mask][dog_mask]")
    elif active:
        filters.append(f"[{indexes['circle_mask']}:v]format=gray[{active[0]}_mask]")
    for speaker in active:
        filters.append(
            f"[{indexes[f'{speaker}_talk']}:v]fps={VIDEO_FPS},"
            "scale=252:252:force_original_aspect_ratio=increase,crop=252:252,setsar=1,format=rgba"
            f"[{speaker}_square];[{speaker}_square][{speaker}_mask]alphamerge[{speaker}_talk_circle]"
        )
    cat_talk = "[cat_talk_circle]" if talk_videos["cat"] else f"[{indexes['cat_talk']}:v]"
    dog_talk = "[dog_talk_circle]" if talk_videos["dog"] else f"[{indexes['dog_talk']}:v]"
    filters.extend([
        f"[v_sub][{indexes['cat_idle']}:v]overlay=x=42:y=817.5:enable='{speech_window}*not({cat_speaking})'[v_cat_idle]",
        f"[v_cat_idle]{cat_talk}overlay=x=42:y='804+6*sin(t*14)':eval=frame:enable='{cat_speaking}'[v_cat_talk]",
    ])
    stage = "v_cat_talk"
    if talk_videos["cat"]:
        filters.append(
            f"[{stage}][{indexes['cat_ring']}:v]overlay=x=42:y='804+6*sin(t*14)':eval=frame:enable='{cat_speaking}'[v_cat_speaking]"
        )
        stage = "v_cat_speaking"
    filters.extend([
        f"[{stage}][{indexes['dog_idle']}:v]overlay=x=1653:y=817.5:enable='{speech_window}*not({dog_speaking})'[v_dog_idle]",
        f"[v_dog_idle]{dog_talk}overlay=x=1653:y='804+6*sin(t*16)':eval=frame:enable='{dog_speaking}'[v_dog_talk]",
    ])
    stage = "v_dog_talk"
    if talk_videos["dog"]:
        filters.append(
            f"[{stage}][{indexes['dog_ring']}:v]overlay=x=1653:y='804+6*sin(t*16)':eval=frame:enable='{dog_speaking}'[v_dog_speaking]"
        )
        stage = "v_dog_speaking"
    filters.append(f"[{stage}]null[v_out]")
    command.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[v_out]", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", VIDEO_CRF,
        "-r", str(VIDEO_FPS), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest", output_path,
    ])
    subprocess.run(command, check=True)


def _render_tutorial_short(tutorial):
    lines = tutorial.get("short_lines") or []
    if len(lines) < 2:
        raise RuntimeError("Tutorial short script is missing dialogue lines.")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(
            lambda item: synth_audio_segment((item[0], (item[1]["role"], item[1]["text"])), "tshort"),
            list(enumerate(lines)),
        ))
    results.sort(key=lambda item: item[0])
    with open("tutorial_short_audio.txt", "w", encoding="utf-8") as handle:
        for _, filename, _, _ in results:
            handle.write(f"file '{filename}'\n")
    _concat_media("tutorial_short_audio.txt", "tutorial_short.mp3")
    duration = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", "tutorial_short.mp3"]
    ).decode().strip())
    events = []
    clock = 0.0
    for _, _, spoken, segment_duration in results:
        clean = presentation.strip_bracket_tags(re.sub(r"[{}\\]", "", spoken))
        chunks = split_short_subtitle_text(clean, max_width=11, shrink_limit=11)
        total_width = sum(short_subtitle_visual_width(chunk) for chunk, _ in chunks) or 1
        segment_time = clock
        for index, (chunk, scale_percent) in enumerate(chunks):
            end = clock + segment_duration if index == len(chunks) - 1 else segment_time + segment_duration * short_subtitle_visual_width(chunk) / total_width
            text = chunk if scale_percent == 100 else f"{{\\fscx{scale_percent}\\fscy{scale_percent}}}{chunk}"
            events.append(
                f"Dialogue: 0,{fmt_ass_t(segment_time)},{fmt_ass_t(end)},Default,,110,110,0,,{text}"
            )
            segment_time = end
        clock += segment_duration
    ass = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n"
        "PlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans CJK TC,62,&H00FFFFFF,&H000000FF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,4,0,2,110,110,420,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events)
    )
    with open("tutorial_short.ass", "w", encoding="utf-8") as handle:
        handle.write(ass)
    hook = html.escape(_fit_cjk_hook(tutorial.get("title") or "", "成本帶怎麼看"))
    badge = html.escape(presentation.tutorial_badge(tutorial.get("ep_id", "EP")))
    cards = []
    card_clock = 0.0
    for index, line in enumerate(lines):
        phrase = presentation.fit_complete_phrase(line.get("text"), 6, 18, "先看結構")
        line_duration = (
            float(results[index][3])
            if index < len(results)
            else 0.0
        )
        if line_duration <= 0:
            continue
        cards.append(
            f'<article style="--card-delay:{card_clock:.3f}s;'
            f'--card-duration:{line_duration:.3f}s">'
            f'{html.escape(phrase)}</article>'
        )
        card_clock += line_duration
    def png_data(path):
        with Image.open(path) as image:
            buffer = io.BytesIO()
            image.convert("RGBA").save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode("ascii")

    host_assets = create_speaker_avatars({
        "cat": "cat_vtober.mp4" if os.path.exists("cat_vtober.mp4") else None,
        "dog": "dor_vtober.mp4" if os.path.exists("dor_vtober.mp4") else None,
    })
    hosts = [
        f'<img class="host cat" alt="" src="data:image/png;base64,{png_data(host_assets["cat_idle"])}">',
        f'<img class="host dog" alt="" src="data:image/png;base64,{png_data(host_assets["dog_idle"])}">',
    ]
    talk_sources = {
        "女": png_data(host_assets["cat_speaking"]),
        "男": png_data(host_assets["dog_speaking"]),
    }
    clock = 0.0
    for index, (_, _, _, segment_duration) in enumerate(results):
        role = lines[index].get("role") if index < len(lines) else "男"
        side = "cat" if role == "女" else "dog"
        hosts.append(
            f'<img class="host {side} talk" alt="" src="data:image/png;base64,{talk_sources.get(role, talk_sources["男"])}" '
            f'style="animation-delay:{clock:.3f}s;animation-duration:{max(segment_duration, 0.1):.3f}s">'
        )
        clock += segment_duration
    avatars = "".join(hosts)
    short_broll_path = None
    try:
        short_broll_path = broll_engine.fetch_pixabay_broll_reel(
            presentation.assign_broll_query({
                "title": tutorial.get("title", ""),
                "body": " ".join(str(line.get("text") or "") for line in lines),
                "layout": "",
            }),
            card_clock,
            orientation=broll_engine.VERTICAL,
            clip_seconds=4.0,
            max_clips=12,
        )
    except Exception as error:
        print(f"Tutorial Shorts Pixabay 取得失敗，改用動態背景：{error}")
    if short_broll_path:
        with open(short_broll_path, "rb") as handle:
            short_broll_data = base64.b64encode(handle.read()).decode("ascii")
        short_broll_markup = (
            '<video class="tutorial-broll" autoplay muted playsinline preload="auto" '
            f'src="data:video/mp4;base64,{short_broll_data}"></video>'
        )
    else:
        short_broll_markup = ""
        print("Tutorial Shorts 未取得新直式素材，改用原生動態背景，不中斷製片。")
    short_html = f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><style>
{presentation.GLOBAL_DARK_CSS}
html,body {{ margin:0; width:1080px; height:1920px; overflow:hidden; color:#f8fafc; font-family:'Noto Sans CJK TC',sans-serif; }}
body {{ background:#070b14; }}
body::before {{ content:""; position:absolute; inset:-8%;
  background:radial-gradient(circle at 50% 30%,rgba(56,189,248,.25),transparent 42%),
  linear-gradient(rgba(56,189,248,.08) 1px,transparent 1px),linear-gradient(90deg,rgba(56,189,248,.08) 1px,transparent 1px);
  background-size:auto,48px 48px,48px 48px; animation:flow 14s linear infinite; }}
@keyframes flow {{ to {{ transform:translate3d(48px,24px,0); }} }}
.tutorial-broll {{ position:absolute; inset:0; width:100%; height:100%;
  object-fit:cover; z-index:0; opacity:.76; }}
body::after {{ content:""; position:absolute; inset:0; z-index:1; background:rgba(3,8,18,.14); }}
.badge {{ position:absolute; top:70px; left:50px; right:50px; z-index:2; color:#f59e0b; font-size:40px; font-weight:800; }}
h1 {{ position:absolute; top:160px; left:50px; right:50px; z-index:2; font-size:68px; line-height:1.2; }}
.deck {{ position:absolute; left:50px; right:50px; top:460px; height:900px; z-index:2; }}
article {{ position:absolute; inset:0; display:grid; place-items:center; padding:48px; border-radius:36px;
  background:rgba(15,23,42,.42); border:4px solid #f59e0b; font-size:64px; font-weight:800; text-align:center;
  opacity:0; animation:card var(--card-duration,2s) linear both;
  animation-delay:var(--card-delay,0s); }}
@keyframes card {{
  0% {{ opacity:0; transform:scale(.96); }}
  4%,94% {{ opacity:1; transform:scale(1); }}
  100% {{ opacity:0; transform:scale(.98); }}
}}
.host {{ position:absolute; bottom:90px; z-index:3; width:240px; height:240px; border-radius:50%; object-fit:cover; background:#111827; }}
.host.cat {{ left:150px; }}
.host.dog {{ right:150px; }}
.host.talk {{ opacity:0; animation:speak linear 1; }}
@keyframes speak {{ 0%,100% {{ opacity:1; }} }}
</style></head><body>{short_broll_markup}<div class="badge">{badge}</div><h1>{hook}</h1><div class="deck">{''.join(cards)}</div>{avatars}</body></html>"""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            with tempfile.TemporaryDirectory(prefix="tshort_") as video_dir:
                context = browser.new_context(
                    viewport={"width": 1080, "height": 1920},
                    record_video_dir=video_dir,
                    record_video_size={"width": 1080, "height": 1920},
                )
                page = context.new_page()
                video = page.video
                try:
                    page.set_content(short_html, wait_until="load")
                    page.wait_for_timeout(max(1, round(duration * 1000)))
                finally:
                    context.close()
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-i", video.path(),
                        "-vf", f"fps={VIDEO_FPS},scale=1080:1920:flags=lanczos,format=yuv420p",
                        "-t", f"{duration:.6f}", "-an", "-r", str(VIDEO_FPS),
                        "-c:v", "libx264", "-preset", "medium", "-crf", VIDEO_CRF,
                        "-pix_fmt", "yuv420p", "tutorial_short_visual.mp4",
                    ],
                    check=True,
                )
        finally:
            browser.close()
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", "tutorial_short_visual.mp4", "-i", "tutorial_short.mp3",
            "-vf", "ass=tutorial_short.ass",
            "-c:v", "libx264", "-preset", "medium", "-crf", VIDEO_CRF,
            "-r", str(VIDEO_FPS), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-shortest", "tutorial_short.mp4",
        ],
        check=True,
    )
    return "tutorial_short.mp4", duration


def _write_broadcast_ass(path, timed_lines, start_time):
    """66pt 底部字幕，左右讓開頭像，與每日晨報同一套安全區。"""
    cc = OpenCC("s2twp")
    events = []
    clock = start_time
    for spoken, duration in timed_lines:
        text = presentation.strip_bracket_tags(presentation.display_text(spoken))
        segments = [
            part.strip()
            for part in re.split(r"[，。！？、；：…!?;\n]+", cc.convert(text))
            if part.strip()
        ]
        pieces = []
        for segment in segments:
            if len(segment) > 24:
                pieces.extend(presentation.split_keeping_numbers(segment, 20))
            else:
                pieces.append(segment)
        pieces = [re.sub(r"\s+", " ", piece).strip() for piece in pieces if piece.strip()]
        total_chars = sum(len(piece) for piece in pieces)
        if total_chars == 0 or duration <= 0:
            clock += max(duration, 0)
            continue
        segment_cur = clock
        for index, piece in enumerate(pieces):
            sub_txt = re.sub(r"\s+", " ", re.sub(punct_pat, " ", piece)).strip()
            sub_txt = presentation.strip_bracket_tags(sub_txt)
            if not sub_txt:
                continue
            sub_end = clock + duration if index == len(pieces) - 1 else segment_cur + duration * (len(piece) / total_chars)
            highlighted = re.sub(kw_pat, r"{\\b1\\c&H0024BFFF&}\1{\\b0\\c&H00FFFFFF&}", sub_txt)
            events.append(
                f"Dialogue: 0,{fmt_ass_t(segment_cur)},{fmt_ass_t(sub_end)},Default,,315,315,0,,{highlighted}"
            )
            segment_cur = sub_end
        clock += duration
    header = (
        f"[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {MAIN_VIDEO_WIDTH}\nPlayResY: {MAIN_VIDEO_HEIGHT}\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans CJK TC,66,&H00FFFFFF,&H000000FF,&H00000000,"
        "&H99000000,0,0,0,0,100,100,0,0,3,3,0,2,315,315,60,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(header + "\n".join(events))


def render_tutorial_episode(tutorial, chart_path, intro_seconds=15, outro_seconds=12, outro_pause=1.5):
    """教學長片：依動態知識卡片數量渲染，搭配雙頭像與片頭片尾。"""
    sections = tutorial.get("sections") or []
    if not 1 <= len(sections) <= 8:
        raise RuntimeError("Tutorial render requires 1 to 8 topic-driven sections.")
    cards = tutorial.get("cards") or presentation.build_tutorial_cards(sections, tutorial)
    if not cards:
        raise RuntimeError("Tutorial script has no spoken lines.")
    print(f"教學分鏡 {len(cards)} 張。")
    flat = []
    for card in cards:
        for line in card.get("lines") or []:
            flat.append((line.get("role") or "男", line.get("text") or ""))
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(
            lambda item: synth_audio_segment((item[0], item[1]), "tseg"),
            list(enumerate(flat)),
        ))
    results.sort(key=lambda item: item[0])
    intro_dur, has_intro = _tutorial_intro_and_outro(intro_seconds, outro_seconds, outro_pause)
    cursor = intro_dur
    speaker_intervals = {"F": [], "M": []}
    card_starts = []
    line_cursor = 0
    card_durations = []
    for card in cards:
        card_starts.append(cursor)
        card_duration = 0.0
        for line in card.get("lines") or []:
            duration = results[line_cursor][3]
            speaker = "F" if line.get("role") == "女" else "M"
            speaker_intervals[speaker].append((cursor, cursor + duration))
            cursor += duration
            card_duration += duration
            line_cursor += 1
        card_durations.append(max(1.0, card_duration))
    speech_end = cursor
    with open("tutorial_audio.txt", "w", encoding="utf-8") as handle:
        if has_intro:
            handle.write("file 'intro_cut.mp3'\n")
        for _, filename, _, _ in results:
            handle.write(f"file '{filename}'\n")
        handle.write("file 'outro_pause.mp3'\n")
        handle.write("file 'outro_music.mp3'\n")
    _concat_media("tutorial_audio.txt", "tutorial.mp3")
    mix_voice_with_bed("tutorial.mp3", "tutorial_bed.mp3", card_starts)
    chart_markup = ""
    if chart_path and os.path.exists(chart_path):
        with open(chart_path, "rb") as chart_file:
            encoded = base64.b64encode(chart_file.read()).decode("ascii")
        chart_markup = f'<img alt="" src="data:image/png;base64,{encoded}">'
    broll_engine.reset_episode_rotation()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            if not broll_engine._api_key():
                print("[Tutorial] 未設定 PIXABAY_API_KEY；改用原生動態背景，不中斷製片。")
            for index, card in enumerate(cards, 1):
                markup = chart_markup if card.get("layout") == "chart" else ""
                query = presentation.assign_broll_query({
                    "title": card.get("title", ""),
                    "body": " ".join(str(card.get(key) or "") for key in ("headline", "myth", "truth")),
                    "layout": "",
                })
                try:
                    broll_path = broll_engine.fetch_pixabay_broll_reel(
                        query,
                        card_durations[index - 1],
                        orientation=broll_engine.HORIZONTAL,
                        clip_seconds=4.0,
                        max_clips=4,
                    )
                except Exception as error:
                    print(f"[Tutorial] 第 {index} 張 Pixabay 素材取得失敗，改用動態背景：{error}")
                    broll_path = None
                if not broll_path:
                    print(f"[Tutorial] 第 {index} 張沒有新 Pixabay 素材，改用動態背景，不重複舊素材。")
                _record_tutorial_card(
                    browser, index, card, card_durations[index - 1], markup, broll_path
                )
        finally:
            browser.close()
    with open("tutorial_video.txt", "w", encoding="utf-8") as handle:
        if has_intro:
            handle.write("file 'intro.mp4'\n")
        for index in range(1, len(cards) + 1):
            handle.write(f"file 'tutorial_p{index}.mp4'\n")
        handle.write("file 'outro.mp4'\n")
    _concat_media("tutorial_video.txt", "tutorial_visual.mp4")
    _write_broadcast_ass(
        "tutorial_main.ass",
        [(spoken, duration) for _, _, spoken, duration in results],
        intro_dur,
    )
    _mux_tutorial_avatars(
        "tutorial_visual.mp4", "tutorial_bed.mp3", "tutorial_main.mp4",
        speaker_intervals, intro_dur, speech_end,
    )
    short_path, short_duration = _render_tutorial_short(tutorial)
    thumb_path = _write_tutorial_thumb(tutorial)
    chapters = [f"00:00 片頭"] if has_intro else []
    for start, card in zip(card_starts, cards):
        chapters.append(f"{int(start) // 60:02d}:{int(start) % 60:02d} {card['title']}")
    return {
        "output_path": "tutorial_main.mp4",
        "short_path": short_path,
        "thumb_path": thumb_path,
        "chapters": chapters,
        "short_duration": short_duration,
    }

