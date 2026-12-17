import os
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw, ImageFont
from opencc import OpenCC
from playwright.sync_api import sync_playwright

from media.audio import mix_voice_with_bed, plan_episode_sfx_cues

from media.timeline import (
    calculate_slide_durations,
    compute_slide_reveal_timestamps,
    extract_dialogues_and_slide_anchors as _extract_dialogues_and_slide_anchors,
)

from media.tts import (
    _ssml_document as _tts_ssml_document,
    _split_tts_text as _tts_split_tts_text,
    synth_audio_segment as _tts_synth_audio_segment,
    create_outro_audio as _tts_create_outro_audio,
)

from media.subtitles import (
    _resolve_reveal_timestamps,
    fmt_ass_t,
    highlight_key_numbers,
    short_subtitle_visual_width,
    split_short_subtitle_text,
    split_caption_by_pixel_width,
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

# Avoid colouring every recurring ticker/indicator name. Highlight only meaningful
# figures and episode-level evidence phrases; generic BTC/RSI/均線 mentions stay neutral.
kw_pat = r'(\$[\d,.]+|\b\d+(?:[,，]\d+)*(?:\.\d+)?%|\d+(?:\.\d+)?(?:億美元|萬美元|億|萬|倍)|單日實現虧損|極度恐慌|長期持有者成本線|槓桿清算|機構去槓桿|資金費率)'
punct_pat = r'[。！？、；「」『』（）【】《》—…!?;:\(\)\[\]]+|(?<!\d)[，,]|[，,](?!\d)|(?<!\d)\.(?!\d)'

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


def extract_dialogues_and_slide_anchors(script, slide_count, visual_slides=None):
    return _extract_dialogues_and_slide_anchors(
        script,
        slide_count,
        normalize_dialogue=script_writer.normalize_long_term_terms,
        visual_slides=visual_slides,
    )


# ── Google TTS 語音合成（相容介面） ──────────────────────────────────────────



def _ssml_document(text):
    return _tts_ssml_document(text, presentation.build_ssml_inner)


def _split_tts_text(text):
    return _tts_split_tts_text(text, presentation.build_ssml_inner)


def synth_audio_segment(item, file_prefix, voice_profile=None, normalize_text=None, display_text_fn=None, pronounce_text=None, prev_pitch_st=None):
    """Shared TTS compatibility entry with per-program voice profiles.

    voice_profile 未傳時預設頻道基準（DAILY_TTS_PROFILE），不再落到
    speaking_rate=1.0——scene_engine 漏傳曾讓整集慢 17%（2026-12-14）。
    """
    if voice_profile is None:
        from media.tts import DAILY_TTS_PROFILE
        voice_profile = DAILY_TTS_PROFILE
    return _tts_synth_audio_segment(
        item,
        file_prefix,
        normalize_text or script_writer.normalize_long_term_terms,
        display_text_fn or presentation.display_text,
        pronounce_text or presentation.pronounce_for_tts,
        presentation.build_ssml_inner,
        voice_profile=voice_profile,
        prev_pitch_st=prev_pitch_st,
    )


def create_outro_audio(outro_duration, outro_pause):
    result = _tts_create_outro_audio(outro_duration, outro_pause)
    os.makedirs("assets/branding", exist_ok=True)
    if os.path.isfile("outro_music.mp3"):
        import shutil
        shutil.copy2("outro_music.mp3", "assets/branding/main_outro_music.mp3")
    return result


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
from media.avatar_compositor import mux_speaker_avatars as _mux_speaker_avatars_impl


def _mux_main_speaker_avatars(video_path, audio_path, output_path, speaker_intervals, speech_start, speech_end, reaction_intervals=None):
    return _mux_speaker_avatars_impl(
        video_path, audio_path, output_path, speaker_intervals, speech_start, speech_end,
        create_speaker_avatars=create_speaker_avatars,
        video_fps=VIDEO_FPS,
        video_crf=VIDEO_CRF,
        subtitle_path="subs.ass",
        audio_bitrate="128k",
        threads=4,
        reaction_intervals=reaction_intervals,
    )



from media.thumbnails import (
    split_thumb_title,
    _cjk_chars,
    _fit_cjk_hook,
    _daily_thumb_hook,
    _draw_impact_thumb as _draw_impact_thumb_impl,
)


def _draw_impact_thumb(image, hook, badges, avatar_box, background_path=None, bottom_stats=None, avatar_path=None):
    return _draw_impact_thumb_impl(
        image, hook, badges, avatar_box, get_system_font_path,
        background_path=background_path, bottom_stats=bottom_stats,
        avatar_path=avatar_path,
    )


# ── 主片 1080p 影音合成 ──────────────────────────────────────────

from media.main_renderer import render_main_video as _render_main_video_impl


def render_main_video(sdata, mdata, dca_data, chart_paths, config, production_core=None):
    # Daily 視覺組裝層重構（Mo 2026-12-14 批准）：預設走新 scene_engine
    # （一幕全幅真實素材、素材事前備好、品牌/播報形式與 Mini Story 一致）。
    # DAILY_SCENE_ENGINE=0 僅供對照舊投影片引擎，不是正式路徑。
    if os.environ.get("DAILY_SCENE_ENGINE", "1").strip().lower() not in (
            "0", "false", "no", "off"):
        from media.scene_engine.renderer import (
            render_main_video as _scene_engine_render,
        )
        return _scene_engine_render(
            sdata, mdata, dca_data, chart_paths, config,
            production_core=production_core)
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
            "mux_speaker_avatars": _mux_main_speaker_avatars,
            "extract_dialogues_and_slide_anchors": extract_dialogues_and_slide_anchors,
            "fmt_ass_t": fmt_ass_t,
            "get_system_font_path": get_system_font_path,
            "mix_voice_with_bed": mix_voice_with_bed,
            "presentation": presentation,
            "render_animated_slide": render_animated_slide,
            "script_writer": script_writer,
            "synth_audio_segment": synth_audio_segment,
            "production_core": production_core,
        },
    )


from media.short_renderer import render_short_video as _render_short_video_impl


def render_short_video(sdata, mdata, config, production_core=None):
    return _render_short_video_impl(
        sdata, mdata, config,
        dependencies={
            "Image": Image,
            "ImageDraw": ImageDraw,
            "ImageFont": ImageFont,
            "get_system_font_path": get_system_font_path,
            "split_caption_by_pixel_width": split_caption_by_pixel_width,
            "OpenCC": OpenCC,
            "ThreadPoolExecutor": ThreadPoolExecutor,
            "sync_playwright": sync_playwright,
            "SHORT_VIDEO_WIDTH": SHORT_VIDEO_WIDTH,
            "SHORT_VIDEO_HEIGHT": SHORT_VIDEO_HEIGHT,
            "SHORT_DESIGN_WIDTH": SHORT_DESIGN_WIDTH,
            "SHORT_DESIGN_HEIGHT": SHORT_DESIGN_HEIGHT,
            "SHORT_OUTPUT_SCALE": SHORT_OUTPUT_SCALE,
            "VIDEO_FPS": VIDEO_FPS,
            "VIDEO_CRF": VIDEO_CRF,
            "broll_engine": broll_engine,
            "fmt_ass_t": fmt_ass_t,
            "highlight_key_numbers": highlight_key_numbers,
            "keyword_pattern": kw_pat,
            "presentation": presentation,
            "script_writer": script_writer,
            "short_subtitle_visual_width": short_subtitle_visual_width,
            "split_short_subtitle_text": split_short_subtitle_text,
            "synth_audio_segment": synth_audio_segment,
            "create_speaker_avatars": create_speaker_avatars,
            "production_core": production_core,
        },
    )


from media.thumbnails import write_tutorial_thumb as _write_tutorial_thumb_impl


def _write_tutorial_thumb(tutorial):
    return _write_tutorial_thumb_impl(
        tutorial, presentation=presentation, get_system_font_path=get_system_font_path
    )


from media.tutorial_assets import tutorial_intro_and_outro as _tutorial_intro_and_outro_impl


def _tutorial_intro_and_outro(intro_seconds, outro_seconds, outro_pause):
    return _tutorial_intro_and_outro_impl(
        intro_seconds, outro_seconds, outro_pause,
        create_outro_audio=create_outro_audio,
        create_outro_frame=create_outro_frame,
        create_outro_video=create_outro_video,
        get_system_font_path=get_system_font_path,
        main_video_width=MAIN_VIDEO_WIDTH,
        main_video_height=MAIN_VIDEO_HEIGHT,
        video_fps=VIDEO_FPS,
        video_crf=VIDEO_CRF,
    )


from media.tutorial_cards import tutorial_card_html as _tutorial_card_html
from media.tutorial_render import record_tutorial_card as _record_tutorial_card_impl


def _record_tutorial_card(browser, index, card, duration, chart_markup, broll_path=None):
    return _record_tutorial_card_impl(
        browser, index, card, duration, chart_markup, broll_path,
        _tutorial_card_html, MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT, VIDEO_FPS, VIDEO_CRF,
    )


from media.avatar_compositor import mux_tutorial_avatars as _mux_tutorial_avatars_impl


def _mux_tutorial_avatars(video_path, audio_path, output_path, speaker_intervals, intro_dur, speech_end, reaction_intervals=None):
    return _mux_tutorial_avatars_impl(
        video_path, audio_path, output_path, speaker_intervals, intro_dur, speech_end,
        reaction_intervals=reaction_intervals,
        create_speaker_avatars=create_speaker_avatars,
        video_fps=VIDEO_FPS,
        video_crf=VIDEO_CRF,
    )


from media.production_core import ProductionCore
from media.tutorial_short import render_tutorial_short as _render_tutorial_short_impl


def _render_tutorial_short(tutorial, production_core=None):
    return _render_tutorial_short_impl(
        tutorial,
        dependencies={
            "Image": Image,
            "ThreadPoolExecutor": ThreadPoolExecutor,
            "sync_playwright": sync_playwright,
            "VIDEO_CRF": VIDEO_CRF,
            "VIDEO_FPS": VIDEO_FPS,
            "get_system_font_path": get_system_font_path,
            "fit_cjk_hook": _fit_cjk_hook,
            "broll_engine": broll_engine,
            "production_core": production_core or ProductionCore("tutorial", broll_engine=broll_engine),
            "create_speaker_avatars": create_speaker_avatars,
            "fmt_ass_t": fmt_ass_t,
            "presentation": presentation,
            "short_subtitle_visual_width": short_subtitle_visual_width,
            "split_short_subtitle_text": split_short_subtitle_text,
            "synth_audio_segment": synth_audio_segment,
        },
    )


from media.broadcast_subtitles import write_broadcast_ass as _write_broadcast_ass_impl


def _write_broadcast_ass(path, timed_lines, start_time):
    return _write_broadcast_ass_impl(
        path, timed_lines, start_time,
        presentation=presentation,
        opencc_class=OpenCC,
        image_class=Image,
        image_draw_class=ImageDraw,
        image_font_class=ImageFont,
        get_system_font_path=get_system_font_path,
        main_video_width=MAIN_VIDEO_WIDTH,
        main_video_height=MAIN_VIDEO_HEIGHT,
        punctuation_pattern=punct_pat,
        keyword_pattern=kw_pat,
        fmt_ass_t=fmt_ass_t,
    )


from media.tutorial_episode import render_tutorial_episode as _render_tutorial_episode_impl


def render_tutorial_episode(tutorial, chart_path, intro_seconds=8, outro_seconds=12, outro_pause=1.5):
    production_core = ProductionCore("tutorial", broll_engine=broll_engine)
    return _render_tutorial_episode_impl(
        tutorial, chart_path, intro_seconds, outro_seconds, outro_pause,
        dependencies={
            "sync_playwright": sync_playwright,
            "presentation": presentation,
            "broll_engine": broll_engine,
            "production_core": production_core,
            "synth_audio_segment": synth_audio_segment,
            "tutorial_intro_and_outro": _tutorial_intro_and_outro,
            "mix_voice_with_bed": mix_voice_with_bed,
            "record_tutorial_card": _record_tutorial_card,
            "write_broadcast_ass": _write_broadcast_ass,
            "mux_tutorial_avatars": _mux_tutorial_avatars,
            "render_tutorial_short": lambda item: _render_tutorial_short(item, production_core=production_core),
            "write_tutorial_thumb": _write_tutorial_thumb,
        },
    )

