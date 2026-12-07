"""常青教學短影音的旁白、字幕、B-roll、頭像與直式成片。"""

import base64
from media.avatar_compositor import _scale_ass_font_sizes
from media.tts import CHANNEL_TTS_PROFILE, write_voice_delivery_audit
import html
import io
import os
import re
import subprocess

from media.browser_capture import BrowserVideoCapture

from media.timeline import NarrationTimeline
from media.storyboard import normalize_scene
from media.ffmpeg_utils import mux_video_audio
from media.short_output import finalize_short_output

from media.subtitles import allocate_single_line_caption_events
from media.shorts_layout import SHORTS_SUBTITLE_BASELINE_RATIO, shorts_subtitle_baseline_y


def render_tutorial_short(tutorial, *, dependencies):
    Image = dependencies["Image"]
    ThreadPoolExecutor = dependencies["ThreadPoolExecutor"]
    sync_playwright = dependencies["sync_playwright"]
    VIDEO_CRF = dependencies["VIDEO_CRF"]
    VIDEO_FPS = dependencies["VIDEO_FPS"]
    get_system_font_path = dependencies["get_system_font_path"]
    fit_cjk_hook = dependencies["fit_cjk_hook"]
    broll_engine = dependencies["broll_engine"]
    production_core = dependencies["production_core"]
    short_broll_scope = production_core.begin_broll_output("short")
    create_speaker_avatars = dependencies["create_speaker_avatars"]
    fmt_ass_t = dependencies["fmt_ass_t"]
    presentation = dependencies["presentation"]
    short_subtitle_visual_width = dependencies["short_subtitle_visual_width"]
    split_short_subtitle_text = dependencies["split_short_subtitle_text"]
    synth_audio_segment = dependencies["synth_audio_segment"]
    lines = tutorial.get("short_lines") or []
    if len(lines) < 2:
        raise RuntimeError("Tutorial short script is missing dialogue lines.")
    results = production_core.synthesize_segments(
        enumerate(lines),
        lambda item: synth_audio_segment(
            (item[0], (item[1]["role"], item[1]["text"])),
            "tshort",
            voice_profile=CHANNEL_TTS_PROFILE,
        ),
        max_workers=4,
        context="Tutorial Shorts",
    )
    short_dialogues = [
        (line.get("role") or "男", line.get("text") or "") for line in lines
    ]
    write_voice_delivery_audit(
        "tutorial_short_voice_delivery_audit.json",
        "tutorial_shorts",
        short_dialogues,
        results,
        CHANNEL_TTS_PROFILE,
        presentation.infer_emotion,
    )
    production_core.assemble_audio_segments(
        [filename for _, filename, _, _ in results],
        "tutorial_short_audio.txt",
        "tutorial_short.mp3",
        absolute_paths=False,
        context="Tutorial Shorts",
    )
    duration = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", "tutorial_short.mp3"]
    ).decode().strip())
    events = []
    subtitle_timeline = []
    narration_segments = []
    narration_timeline = NarrationTimeline()
    short_segment_times = []
    for index, (_, _, spoken, segment_duration) in enumerate(results):
        role = lines[index].get("role") if index < len(lines) else "男"
        segment_start, segment_end = narration_timeline.append(role, segment_duration)
        short_segment_times.append((segment_start, segment_end, role))
        narration_segments.append({
            "segment": index + 1, "speaker": role,
            "start_seconds": round(segment_start, 3),
            "end_seconds": round(segment_end, 3), "text": spoken,
        })
        clean = presentation.strip_bracket_tags(re.sub(r"[{}\\]", "", spoken))
        chunks = split_short_subtitle_text(clean, max_width=10, shrink_limit=10)
        timed_chunks = allocate_single_line_caption_events(
            [chunk for chunk, _scale in chunks],
            segment_start,
            segment_end,
            weight_fn=short_subtitle_visual_width,
        )
        for chunk_index, ((chunk, segment_time, end_time), (_original_chunk, scale_percent)) in enumerate(zip(timed_chunks, chunks)):
            text = chunk if scale_percent == 100 else f"{{\\fscx{scale_percent}\\fscy{scale_percent}}}{chunk}"
            events.append(
                f"Dialogue: 0,{fmt_ass_t(segment_time)},{fmt_ass_t(end_time)},Default,,220,220,18,,{{\\an2\\q2\\pos(540,{shorts_subtitle_baseline_y(1920)})}}{text}"
            )
            subtitle_timeline.append({
                "segment": len(subtitle_timeline) + 1,
                "start_seconds": round(segment_time, 3),
                "end_seconds": round(end_time, 3),
                "text": chunk,
            })
            segment_time = end_time
    if abs(duration - narration_timeline.cursor) > 0.35:
        raise RuntimeError(
            f"Tutorial Shorts timeline mismatch: TTS={narration_timeline.cursor:.3f}s, "
            f"audio={duration:.3f}s"
        )
    ass = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n"
        "PlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans CJK TC,62,&H00FFFFFF,&H000000FF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,4,0,2,220,220,18,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events)
    )
    with open("tutorial_short.ass", "w", encoding="utf-8") as handle:
        handle.write(ass)
    hook = html.escape(fit_cjk_hook(tutorial.get("title") or "", "成本帶怎麼看"))
    badge = html.escape(presentation.tutorial_badge(tutorial.get("ep_id", "EP")))
    cards = []
    for index, line in enumerate(lines):
        phrase = presentation.fit_complete_phrase(line.get("text"), 6, 18, "先看結構")
        if index >= len(short_segment_times):
            continue
        segment_start, segment_end, _role = short_segment_times[index]
        line_duration = segment_end - segment_start
        if line_duration <= 0:
            continue
        cards.append(
            f'<article style="--card-delay:{segment_start:.3f}s;'
            f'--card-duration:{line_duration:.3f}s">'
            f'{html.escape(phrase)}</article>'
        )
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
    for index, _result in enumerate(results):
        if index >= len(short_segment_times):
            continue
        segment_start, segment_end, role = short_segment_times[index]
        side = "cat" if role == "女" else "dog"
        hosts.append(
            f'<img class="host {side} talk" alt="" src="data:image/png;base64,{talk_sources.get(role, talk_sources["男"])}" '
            f'style="animation-delay:{segment_start:.3f}s;animation-duration:{max(segment_end - segment_start, 0.1):.3f}s">'
        )
    short_reaction_events = []
    for index, (_, _filename, spoken, _segment_duration) in enumerate(results):
        if index >= len(short_segment_times):
            continue
        segment_start, segment_end, _role = short_segment_times[index]
        short_reaction_events.append({
            "start_seconds": segment_start,
            "end_seconds": segment_end,
            "text": spoken,
        })
    short_reactions = production_core.schedule_reactions(
        short_reaction_events, narration_timeline.speaker_intervals,
        "tutorial_short_host_reactions.json", report_pipeline="tutorial_short",
    )
    for speaker in ("cat", "dog"):
        reaction_path = f"{speaker}_shocked_react.mp4"
        if not short_reactions.get(speaker) or not os.path.isfile(reaction_path):
            continue
        with open(reaction_path, "rb") as handle:
            reaction_data = base64.b64encode(handle.read()).decode("ascii")
        for reaction in short_reactions[speaker]:
            hosts.append(
                f'<video class="host {speaker} reaction" muted autoplay playsinline loop '
                f'src="data:video/mp4;base64,{reaction_data}" '
                f'style="animation-delay:{reaction["start"]:.3f}s;'
                f'animation-duration:{reaction["end"] - reaction["start"]:.3f}s"></video>'
            )
    cat_nod_smug_intervals = short_reactions.get("cat_nod_smug", [])
    if cat_nod_smug_intervals and os.path.isfile("cat_think_nod_smug_ez.mp4"):
        with open("cat_think_nod_smug_ez.mp4", "rb") as handle:
            nod_smug_data = base64.b64encode(handle.read()).decode("ascii")
        hosts.append(
            '<video class="host cat nod-smug" muted playsinline preload="auto" loop '
            f'src="data:video/mp4;base64,{nod_smug_data}"></video>'
        )
    cat_nod_smug_json = json.dumps(cat_nod_smug_intervals, ensure_ascii=False)
    avatars = "".join(hosts)
    short_broll_query = presentation.assign_broll_query({
        "title": tutorial.get("title", ""),
        "body": " ".join(str(line.get("text") or "") for line in lines),
        "layout": "",
    })
    short_scene = normalize_scene(
        {
            "visual_type": "broll",
            "visual_query": short_broll_query,
            "visual_prompt": tutorial.get("title", ""),
            "motion": "slow_zoom_in",
        },
        1, fallback_query=short_broll_query,
    )
    short_broll_query = short_scene["visual_query"]
    short_broll_path = None
    try:
        # 使用已由 ffprobe 確認的實際語音長度，避免素材請求引用不存在的時間變數。
        short_broll_path = production_core.resolve_scene_asset(
            short_broll_query, duration, broll_engine.VERTICAL,
            clip_seconds=4.0, max_clips=12,
            image_types=("photo",), motion=short_scene["motion"],
            context="Tutorial Shorts",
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
body::before {{ content:""; position:absolute; inset:-8% 0 10%;
  background:radial-gradient(circle at 50% 30%,rgba(56,189,248,.25),transparent 42%),
  linear-gradient(rgba(56,189,248,.08) 1px,transparent 1px),linear-gradient(90deg,rgba(56,189,248,.08) 1px,transparent 1px);
  background-size:auto,48px 48px,48px 48px; animation:flow 14s linear infinite; }}
@keyframes flow {{ to {{ transform:translate3d(48px,24px,0); }} }}
.tutorial-broll {{ position:absolute; inset:0 auto auto 0; width:100%; height:80%;
  object-fit:cover; z-index:0; opacity:.76; }}
body::after {{ content:""; position:absolute; inset:0 0 20%; z-index:1; background:rgba(3,8,18,.14); }}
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
.host {{ position:absolute; bottom:48px; z-index:3; width:288px; height:288px; border-radius:50%; object-fit:cover; background:#111827; }}
.host.cat {{ left:36px; }}
.host.dog {{ right:36px; }}
.host.talk {{ opacity:0; animation:speak linear 1; }}
.host.reaction {{ opacity:0; clip-path:circle(50%); animation:reactionVisible linear both; }}
.host.nod-smug {{ z-index:4; opacity:0; clip-path:circle(50%); pointer-events:none; }}
.host.nod-smug.active {{ opacity:1; }}
@keyframes reactionVisible {{
  0% {{ opacity:0; }} 2%,98% {{ opacity:1; }} 100% {{ opacity:0; }}
}}
@keyframes speak {{ 0%,100% {{ opacity:1; }} }}
.badge {{ font-size:28px !important; }}
h1 {{ font-size:47.6px !important; }}
article {{ font-size:128px !important; }}
</style></head><body>{short_broll_markup}<div class="badge">{badge}</div><h1>{hook}</h1><div class="deck">{''.join(cards)}</div>{avatars}
<script>
const catNodIntervals = {cat_nod_smug_json};
const catNodVideo = document.querySelector(".host.nod-smug");
let activeCatNodIndex = -1;
const reactionClockStart = performance.now();
function updateCatNodReaction() {{
  const elapsed = (performance.now() - reactionClockStart) / 1000;
  const nextIndex = catNodIntervals.findIndex(item => elapsed >= item.start && elapsed < item.end);
  if (catNodVideo && nextIndex !== activeCatNodIndex) {{
    if (activeCatNodIndex >= 0) {{
      catNodVideo.pause();
      catNodVideo.currentTime = 0;
      catNodVideo.classList.remove("active");
    }}
    if (nextIndex >= 0) {{
      catNodVideo.currentTime = 0;
      catNodVideo.classList.add("active");
      const playback = catNodVideo.play();
      if (playback && playback.catch) playback.catch(() => catNodVideo.classList.remove("active"));
    }}
    activeCatNodIndex = nextIndex;
  }}
  requestAnimationFrame(updateCatNodReaction);
}}
requestAnimationFrame(updateCatNodReaction);
</script></body></html>"""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            with BrowserVideoCapture(
                browser,
                viewport={"width": 1080, "height": 1920},
                record_video_size={"width": 1080, "height": 1920},
                prefix="tshort_",
            ) as capture:
                page = capture.page
                page.set_content(short_html, wait_until="load")
                page.wait_for_timeout(max(1, round(duration * 1000)))
                recording_path = capture.close()
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-i", recording_path,
                        "-vf", f"fps={VIDEO_FPS},scale=1080:1920:flags=lanczos,format=yuv420p",
                        "-t", f"{duration:.6f}", "-an", "-r", str(VIDEO_FPS),
                        "-c:v", "libx264", "-preset", "medium", "-crf", VIDEO_CRF,
                        "-pix_fmt", "yuv420p", "tutorial_short_visual.mp4",
                    ],
                    check=True,
                )
        finally:
            browser.close()
    _scale_ass_font_sizes("tutorial_short.ass", 0.88)
    speech_duration = mux_video_audio(
        "tutorial_short_visual.mp4", "tutorial_short.mp3", "tutorial_short.mp4",
        video_filter="ass=tutorial_short.ass",
        fps=VIDEO_FPS,
        crf=VIDEO_CRF,
        preset="medium",
        audio_bitrate="128k",
        expected_duration=duration,
        tolerance=0.5,
        expected_dimensions=(1080, 1920),
    )
    short_finalization = finalize_short_output(
        production_core,
        narration_video_path="tutorial_short.mp4",
        output_path="tutorial_short.mp4",
        normalized_path="tutorial_short_normalized.mp4",
        outro_path="tutorial_short_outro.mp4",
        concat_manifest_path="tutorial_short_final_concat.txt",
        combined_path="tutorial_short_with_outro.mp4",
        narration_duration=speech_duration,
        label="tutorial shorts",
        get_system_font_path=get_system_font_path,
        width=1080,
        height=1920,
        fps=VIDEO_FPS,
        crf=VIDEO_CRF,
        outro_duration=3.0,
        narration_tolerance=0.5,
        final_tolerance=0.5,
    )
    short_outro_duration = short_finalization["outro_duration"]
    short_outro_path = short_finalization["outro_path"]
    actual_duration = short_finalization["expected_duration"]
    speech_duration = short_finalization["verified_duration"]
    production_core.write_broll_output_report(
        "tutorial_short_broll_manifest.json", scope=short_broll_scope,
        report_pipeline="tutorial_short",
        timeline=[{
            "segment": 1,
            "start_seconds": 0.0,
            "end_seconds": round(speech_duration, 3),
            "duration_seconds": round(speech_duration, 3),
            "orientation": "vertical",
            "source": "Pixabay" if short_broll_path else "native_fallback",
            "query": short_broll_query,
            "title": str(tutorial.get("title") or "教學 Shorts"),
            "slide_text": " ".join(str(line.get("text") or "") for line in lines),
            "layout": "full_frame_broll",
            "visual_type": short_scene["visual_type"],
            "motion": short_scene["motion"],
        }],
        extra={
            "output_path": "tutorial_short.mp4",
            "expected_output_duration": round(actual_duration, 3),
            "verified_output_duration": round(actual_duration, 3),
            "brand_outro": {
                "path": short_outro_path,
                "duration_seconds": short_outro_duration,
                "music": False,
            },
            "timeline_source": "TTS segment timeline + ffprobe audio duration",
            "subtitle_timeline": subtitle_timeline,
            "narration_segments": narration_segments,
            "subtitle_window": {
                "start_seconds": 0.0,
                "end_seconds": round(float(speech_duration), 3),
            },
            "subtitle_safe_area": {
                "baseline_y": shorts_subtitle_baseline_y(1920),
                "baseline_ratio": SHORTS_SUBTITLE_BASELINE_RATIO,
            },
        },
    )
    production_core.audit_outputs(
        "tutorial_short_broll_manifest.json",
        {"short": {"path": "tutorial_short.mp4", "expected_duration": actual_duration,
                   "tolerance": 0.5, "expected_dimensions": (1080, 1920)}},
    )
    return "tutorial_short.mp4", actual_duration
