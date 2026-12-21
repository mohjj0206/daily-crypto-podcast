"""共用媒體純函式模組的基本回歸測試。"""

import re
import inspect
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from media.audio import _ambient_pad_samples, _chime_samples
from media.avatars import create_speaker_avatars
from media.branding import (create_intro_frame, create_outro_frame, create_outro_video, prepare_intro_audio, render_intro_video, _topic_bridge_avatar_layout, create_short_outro_video, create_topic_bridge_video)
from media.avatar_compositor import mux_speaker_avatars, mux_tutorial_avatars, mux_vertical_speaker_avatars
from media.broadcast_subtitles import write_broadcast_ass
from media.ffmpeg_utils import concat_media, verify_media_output, write_concat_manifest
from media.subtitles import (
    _resolve_reveal_timestamps,
    fmt_ass_t,
    highlight_key_numbers,
    short_subtitle_visual_width,
    split_short_subtitle_text,
    clean_caption_text,
)
from media.tts import _ssml_document, _split_tts_text
from presentation import build_ssml_inner
from media.thumbnails import _daily_thumb_hook, _fit_cjk_hook
from media.tutorial_cards import tutorial_card_html
from media.visual_composition import build_visual_panel_markup
from media.story_slides import _slide_html
from media.tutorial_render import record_tutorial_card
from media.tutorial_assets import tutorial_intro_and_outro
from media.tutorial_short import render_tutorial_short
from media.thumbnails import write_tutorial_thumb
from media.main_renderer import _verify_rendered_video_duration, render_main_video
from media.short_renderer import render_short_video, _build_short_speaker_timeline
from media.slide_renderer import render_animated_slide
from media.slide_capture import capture_slide_video
from media.topic_art import generate_topic_icon
from media.tutorial_episode import render_tutorial_episode
from media.ffmpeg_utils import escape_filter_path, ensure_nonempty_file, mux_video_audio, verify_media_output
from media.story_subtitles import fmt_ass as story_fmt_ass, clean_subtitle_text
from media.timeline import (
    calculate_slide_durations,
    compute_slide_reveal_timestamps,
    distribute_reveal_timestamps,
    extract_dialogues_and_slide_anchors,
    append_speaker_interval,
    NarrationTimeline,
    rebase_speaker_intervals,
    speaker_interval_expression,
)


class StorySlideEditorialLayoutTests(unittest.TestCase):
    def test_full_bleed_footage_covers_canvas_but_split_panels_preserve_full_asset(self):
        from media.visual_composition import VISUAL_PANEL_CSS
        self.assertIn(".stage .broll, .slide-stage .broll-bg", VISUAL_PANEL_CSS)
        self.assertIn("object-fit:cover !important;", VISUAL_PANEL_CSS)
        self.assertIn(".visual-panel__media video, .visual-panel__media img", VISUAL_PANEL_CSS)
        self.assertIn("object-fit:contain", VISUAL_PANEL_CSS)

    def test_tutorial_card_uses_requested_title_and_body_scale(self):
        markup = tutorial_card_html(
            {"title": "教學主題", "headline": "核心概念", "truth": "這是需要看懂的內容", "layout": "impact"},
            "",
        )
        self.assertIn("font-size:37.8px", markup)
        self.assertIn("font-size:80px", markup)
        self.assertIn("font-size:184px", markup)

    def test_story_slide_omits_orphan_index_numbers_and_uses_content_layout(self):
        markup = _slide_html(
            {
                "big": "交易所流出增加代表什麼",
                "lines": ["長期持有者持續提幣", "短期賣壓可能下降", "仍須觀察現貨成交量"],
                "metrics": [
                    {"label": "交易所流出", "value": "12,500 BTC", "detail": "近七日"},
                    {"label": "現貨成交量", "value": "上升 8%", "detail": "同期比較"},
                ],
            },
            [0.0, 2.0],
            None,
            "01",
        )
        self.assertIn("layout-metrics", markup)
        self.assertNotIn('<span class="insight-index">', markup)
        self.assertIn("長期持有者持續提幣", markup)


class TutorialSupportModuleTests(unittest.TestCase):
    def test_extracted_tutorial_helpers_are_importable(self):
        self.assertTrue(callable(mux_tutorial_avatars))
        self.assertTrue(callable(write_broadcast_ass))
        self.assertTrue(callable(concat_media))
        self.assertTrue(callable(tutorial_intro_and_outro))
        self.assertTrue(callable(render_tutorial_short))
        self.assertTrue(callable(write_tutorial_thumb))


class TutorialEpisodeModuleTests(unittest.TestCase):
    def test_tutorial_episode_orchestrator_is_exposed_without_rendering(self):
        self.assertTrue(callable(render_tutorial_episode))


class AvatarCompositorSubtitleScalingTests(unittest.TestCase):
    def test_missing_optional_ass_file_is_ignored(self):
        from media.avatar_compositor import _scale_ass_font_sizes
        with tempfile.TemporaryDirectory() as directory:
            missing = os.path.join(directory, "missing.ass")
            _scale_ass_font_sizes(missing, 0.8)
            self.assertFalse(os.path.exists(missing))

    def test_ass_font_scaling_is_idempotent(self):
        from media.avatar_compositor import _scale_ass_font_sizes
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "captions.ass")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "[Script Info]\nScriptType: v4.00+\n\n"
                    "[V4+ Styles]\n"
                    "Format: Name, Fontname, Fontsize, PrimaryColour\n"
                    "Style: Default,Arial,40,&H00FFFFFF\n"
                )
            _scale_ass_font_sizes(path, 0.88)
            first = open(path, "r", encoding="utf-8").read()
            _scale_ass_font_sizes(path, 0.88)
            second = open(path, "r", encoding="utf-8").read()
            self.assertEqual(first, second)
            # 第七輪小修：縮放後墊高到燒錄字幕下限名義 72（墨高 ≥42px），
            # 不再是 40×0.88=35（墨高約 22px）。
            self.assertIn("Style: Default,Arial,72,", second)


class MainRendererModuleTests(unittest.TestCase):
    def test_main_renderer_is_exposed_without_starting_pipeline(self):
        self.assertTrue(callable(render_main_video))

    def test_main_renderer_requests_enough_unique_broll_clips(self):
        import inspect

        source = inspect.getsource(render_main_video)
        self.assertIn("max_clips=min(24, max(12, int(math.ceil(slide_duration / 4.0))))", source)
        self.assertIn('"pixabay_seconds": round(pixabay_seconds, 3)', source)
        self.assertIn('float(item.get("pixabay_seconds") or 0.0)', source)


    def test_final_video_duration_matches_expected_timeline(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "output.mp4")
            with open(path, "wb") as handle:
                handle.write(b"rendered-video")
            with patch(
                "media.ffmpeg_utils.subprocess.run",
                return_value=SimpleNamespace(
                    stdout='{"format":{"duration":"601.42"},"streams":[{"codec_type":"video"},{"codec_type":"audio"}]}'
                ),
            ) as run:
                actual = _verify_rendered_video_duration(path, 601.0)

        self.assertAlmostEqual(actual, 601.42)
        self.assertEqual(run.call_args.kwargs["timeout"], 30)
        self.assertEqual(run.call_args.kwargs["check"], True)

    def test_final_video_duration_rejects_short_render(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "output.mp4")
            with open(path, "wb") as handle:
                handle.write(b"rendered-video")
            with patch(
                "media.ffmpeg_utils.subprocess.run",
                return_value=SimpleNamespace(
                    stdout='{"format":{"duration":"590.0"},"streams":[{"codec_type":"video"},{"codec_type":"audio"}]}'
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "duration mismatch"):
                    _verify_rendered_video_duration(path, 601.0)

    def test_final_video_duration_rejects_unreadable_output(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "output.mp4")
            with open(path, "wb") as handle:
                handle.write(b"rendered-video")
            with patch(
                "media.ffmpeg_utils.subprocess.run",
                side_effect=subprocess.CalledProcessError(1, "ffprobe"),
            ):
                with self.assertRaisesRegex(RuntimeError, "Unable to inspect"):
                    _verify_rendered_video_duration(path, 601.0)

    def test_final_video_duration_rejects_missing_audio_stream(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "silent.mp4")
            with open(path, "wb") as handle:
                handle.write(b"rendered-video")
            with patch(
                "media.ffmpeg_utils.subprocess.run",
                return_value=SimpleNamespace(
                    stdout='{"format":{"duration":"601.0"},"streams":[{"codec_type":"video"}]}'
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "stream validation failed"):
                    verify_media_output(path, expected_duration=601.0)

    def test_portrait_validation_accepts_1080x1920_short(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "portrait.mp4")
            with open(path, "wb") as handle:
                handle.write(b"rendered-video")
            with patch(
                "media.ffmpeg_utils.subprocess.run",
                return_value=SimpleNamespace(
                    stdout='{"format":{"duration":"12.0"},"streams":[{"codec_type":"video","width":1080,"height":1920},{"codec_type":"audio"}]}'
                ),
            ) as run:
                self.assertEqual(
                    verify_media_output(
                        path, expected_dimensions=(1080, 1920), require_audio=True
                    ),
                    12.0,
                )
        self.assertIn("width,height", run.call_args.args[0][run.call_args.args[0].index("-show_entries") + 1])

    def test_portrait_validation_rejects_landscape_short(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "landscape.mp4")
            with open(path, "wb") as handle:
                handle.write(b"rendered-video")
            with patch(
                "media.ffmpeg_utils.subprocess.run",
                return_value=SimpleNamespace(
                    stdout='{"format":{"duration":"12.0"},"streams":[{"codec_type":"video","width":1920,"height":1080},{"codec_type":"audio"}]}'
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "dimensions mismatch.*1920x1080"):
                    verify_media_output(
                        path, expected_dimensions=(1080, 1920), require_audio=True
                    )

    def test_video_only_validation_can_be_requested_explicitly(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "silent-preview.mp4")
            with open(path, "wb") as handle:
                handle.write(b"rendered-video")
            with patch(
                "media.ffmpeg_utils.subprocess.run",
                return_value=SimpleNamespace(
                    stdout='{"format":{"duration":"12.0"},"streams":[{"codec_type":"video"}]}'
                ),
            ):
                self.assertEqual(
                    verify_media_output(path, expected_duration=12.0, require_audio=False),
                    12.0,
                )

    def test_duration_uses_video_stream_not_container_when_audio_tail_longer(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "output.mp4")
            with open(path, "wb") as handle:
                handle.write(b"rendered-video")
            with patch(
                "media.ffmpeg_utils.subprocess.run",
                return_value=SimpleNamespace(
                    stdout='{"format":{"duration":"680.74"},"streams":[{"codec_type":"video","duration":"675.58"},{"codec_type":"audio","duration":"680.74"}]}'
                ),
            ):
                # run 49085360322：容器 680.74s、影片軌 675.58s、預期 675.68s。
                # 舊程式用容器長度比對，差 5.06s 超過 1.25s 容差而誤判失敗；
                # 修正後以影片軌長度比對，差 0.10s，應通過並回傳影片軌長度。
                self.assertAlmostEqual(
                    verify_media_output(path, expected_duration=675.68),
                    675.58,
                    places=2,
                )


class ShortRendererModuleTests(unittest.TestCase):
    def test_short_renderer_is_exposed_without_starting_pipeline(self):
        self.assertTrue(callable(render_short_video))

    def test_adaptive_short_layout_keeps_absolute_cards_inside_panel(self):
        source = inspect.getsource(render_short_video)
        self.assertIn("min-height:520px", source)
        self.assertNotIn('setProperty("min-height", "0px"', source)


class SlideCaptureModuleTests(unittest.TestCase):
    def test_slide_capture_helper_is_importable_without_launching_browser(self):
        self.assertTrue(callable(capture_slide_video))


class SlideRendererModuleTests(unittest.TestCase):
    def test_slide_renderer_is_exposed_without_browser_launch(self):
        self.assertTrue(callable(render_animated_slide))


class TopicArtModuleTests(unittest.TestCase):
    def test_topic_icon_generator_is_exposed_without_network_requests(self):
        self.assertTrue(callable(generate_topic_icon))


class TutorialCardModuleTests(unittest.TestCase):
    def test_tutorial_renderer_is_exposed_without_launching_browser(self):
        self.assertTrue(callable(record_tutorial_card))

    def test_media_engine_compatibility_renderer_has_tutorial_card_html_dependency(self):
        import media_engine

        markup = media_engine._tutorial_card_html(
            {"title": "教學主題", "headline": "核心概念", "truth": "必要內容"}, ""
        )
        self.assertIn("教學主題", markup)
        self.assertIn("核心概念", markup)

    def test_shared_visual_panel_escapes_caption_and_embeds_video(self):
        import os
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as handle:
            handle.write(b"test-video-bytes")
            path = handle.name
        try:
            markup = build_visual_panel_markup(
                path, title="<UTXO> flow", visual_type="photo"
            )
            self.assertIn("visual-panel--photo", markup)
            self.assertIn("&lt;UTXO&gt; flow", markup)
            self.assertIn("data:video/mp4;base64,", markup)
            self.assertIn("visual-panel__media", markup)
        finally:
            os.unlink(path)

    def test_tutorial_card_escapes_untrusted_text(self):
        markup = tutorial_card_html({"title": "<BTC>", "headline": "A & B", "truth": "<script>alert(1)</script>"}, "")
        self.assertIn("&lt;BTC&gt;", markup)
        self.assertIn("A &amp; B", markup)
        self.assertNotIn("<script>alert(1)</script>", markup)


class BrandingModuleTests(unittest.TestCase):
    def test_minimal_story_uses_full_bleed_scene_even_if_old_side_panel_hint_is_present(self):
        import os
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as handle:
            handle.write(b"x" * 2048)
            path = handle.name
        try:
            markup = _slide_html({
                "big": "UTXO 交易流程",
                "lines": ["輸入轉換成未花費輸出"],
                "visual_type": "photo",
                "composition": "side_panel",
                "visual_prompt": "UTXO transaction flow documentary footage",
            }, [], path, "01", slide_duration=8)
            self.assertRegex(markup, r'class="stage layout-[a-z-]+(?: layout-variant-[0-2])?(?: content-(?:dense|long))? has-broll"')
            self.assertIn('<video class="broll" autoplay muted loop playsinline', markup)
            self.assertIn(".stage.has-broll::after", markup)
            self.assertNotIn('<div class="story-composition"', markup)
            self.assertNotIn('<div class="visual-panel', markup)
        finally:
            os.unlink(path)

    def test_minimal_story_renders_storyboard_emphasis_overlay_safely(self):
        markup = _slide_html({
            "big": "鏈上資金流向",
            "lines": ["交易所流入增加"],
            "overlay_text": "本頁核心：資金方向",
            "emphasis_words": ["交易所", "<BTC>"],
        }, [], None, "01", slide_duration=8)
        self.assertIn("本頁核心：資金方向", markup)
        self.assertIn("<b>交易所</b>", markup)
        self.assertIn("&lt;BTC&gt;", markup)
        self.assertIn("visual-overlay", markup)

    def test_tutorial_card_uses_full_bleed_footage_instead_of_decorative_side_panel(self):
        import os
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as handle:
            handle.write(b"test-video-bytes")
            path = handle.name
        try:
            markup = tutorial_card_html({
                "layout": "impact",
                "title": "UTXO 機制",
                "headline": "輸入與輸出",
                "truth": "每筆交易建立新的輸出",
                "visual_type": "photo",
                "composition": "side_panel",
                "visual_prompt": "transaction input output documentary footage",
            }, "", path)
            self.assertIn("tutorial-composition", markup)
            self.assertIn('<video autoplay muted loop playsinline', markup)
            self.assertNotIn('<div class="visual-panel', markup)
            self.assertIn("object-fit:cover", markup)
            self.assertIn(".safe {", markup)
            self.assertIn("background:transparent!important", markup)
        finally:
            os.unlink(path)

    def test_tutorial_card_renders_storyboard_emphasis_overlay_safely(self):
        markup = tutorial_card_html({
            "title": "鏈上數據",
            "headline": "資金正在移動",
            "truth": "觀察交易所流入",
            "overlay_text": "本頁核心：資金方向",
            "emphasis_words": ["交易所", "<BTC>"],
        }, "")
        self.assertIn("本頁核心：資金方向", markup)
        self.assertIn("<b>交易所</b>", markup)
        self.assertIn("&lt;BTC&gt;", markup)
        self.assertIn("visual-overlay", markup)


    def test_special_topic_uses_full_bleed_footage_and_transparent_editorial_type(self):
        from pathlib import Path
        source = Path("build_special_topic.py").read_text(encoding="utf-8")
        self.assertIn("Transparent editorial typography over full-frame footage", source)
        self.assertIn('composition = "none" if _chart_path else "full_bleed"', source)
        self.assertIn('scene["composition"] == "split_panel"', source)
        self.assertNotIn('draw.rectangle((60, 115, 1220, 610)', source)
        self.assertNotIn('scene["composition"] == "side_panel"', source)

    def test_special_topic_delegates_outro_rendering_to_shared_branding_core(self):
        from pathlib import Path
        import ast

        source = Path("build_special_topic.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        functions = {
            node.name: ast.get_source_segment(source, node)
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertIn("_create_shared_outro_frame(", functions["create_outro_frame"])
        self.assertIn("_create_shared_outro_video(", functions["make_outro_assets"])
        self.assertNotIn("Image.new(", functions["create_outro_frame"])
        self.assertNotIn('"outro.mp4"', functions["make_outro_assets"])

    def test_shared_outro_frame_accepts_program_specific_copy_and_layout(self):
        import inspect

        signature = inspect.signature(create_outro_frame)
        for parameter in (
            "title", "subtitle", "avatar_path", "avatar_size",
            "avatar_position", "panels", "output_path",
        ):
            self.assertIn(parameter, signature.parameters)


    def test_shared_intro_frame_preserves_program_specific_branding(self):
        from unittest.mock import patch

        with patch("PIL.Image.Image.save") as save, patch(
            "PIL.ImageFont.truetype", return_value=None
        ), patch("PIL.ImageDraw.ImageDraw.text"):
            output = create_intro_frame(
                1280, 720, lambda: "/fonts/test.ttf",
                title="測試節目", subtitle="測試副標",
                title_font_size=42, subtitle_font_size=34,
                title_y=558, subtitle_y=615,
                reference_width=1280, reference_height=720,
                inner_frame={"rectangle": (404, 49, 876, 521), "color": "#38d9e6"},
            )
        self.assertEqual(output, "intro_frame.png")
        save.assert_called_once_with("intro_frame.png")

    def test_daily_and_special_topic_delegate_intro_frame_to_shared_branding(self):
        from pathlib import Path
        import ast

        daily = Path("media/main_renderer.py").read_text(encoding="utf-8")
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        self.assertIn("create_intro_frame(", daily)
        self.assertIn("_create_shared_intro_frame(", special)
        tree = ast.parse(special)
        make_intro = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "make_intro_frame"
        )
        source = ast.get_source_segment(special, make_intro)
        self.assertNotIn("Image.new(", source)

    def test_intro_audio_uses_shared_dynamic_fade_and_returns_real_duration(self):
        with patch("media.branding.probe_media_duration", side_effect=[4.0, 15.0]), patch(
            "media.branding.subprocess.run"
        ) as run:
            actual = prepare_intro_audio("source.mp3", "intro_cut.mp3")

        command = run.call_args.args[0]
        audio_filter = command[command.index("-af") + 1]
        self.assertIn("afade=t=out:st=2.500:d=1.500", audio_filter)
        self.assertIn("apad=whole_dur=15", audio_filter)
        self.assertEqual(command[-1], "intro_cut.mp3")
        self.assertEqual(actual, 15.0)

    def test_intro_video_renderer_owns_common_encoding_contract(self):
        with patch("media.branding.subprocess.run") as run:
            output = render_intro_video(
                ["-i", "source.mp4"],
                "[0:v]scale=1920:1080[output]",
                "output",
                "intro.mp4",
                duration=15,
                fps=24,
                crf="20",
            )

        command = run.call_args.args[0]
        self.assertIn("-filter_complex", command)
        self.assertEqual(command[command.index("-map") + 1], "[output]")
        self.assertIn("libx264", command)
        self.assertIn("yuv420p", command)
        self.assertEqual(output, "intro.mp4")
        self.assertTrue(run.call_args.kwargs["check"])

    def test_daily_special_topic_and_tutorial_use_shared_intro_services(self):
        from pathlib import Path

        daily = Path("media/main_renderer.py").read_text(encoding="utf-8")
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        tutorial = Path("media/tutorial_assets.py").read_text(encoding="utf-8")
        for source in (daily, special, tutorial):
            self.assertIn("prepare_intro_audio", source)
        # P0：Daily 片頭改走共用 Hook 卡（內部仍呼叫 render_intro_video），
        # 其餘節目維持直接呼叫 render_intro_video。
        self.assertIn("render_intro_with_hook_card", daily)
        for source in (special, tutorial):
            self.assertIn("render_intro_video", source)


    def test_special_topic_uses_shared_narration_timeline_and_host_compositor(self):
        from pathlib import Path

        source = Path("build_special_topic.py").read_text(encoding="utf-8")
        self.assertIn("NarrationTimeline(start_time=intro_duration)", source)
        self.assertIn("SPECIAL_SPEAKER_INTERVALS = narration_timeline.speaker_intervals", source)
        self.assertIn("mux_speaker_avatars(", source)
        self.assertIn('subtitle_path="subs_topic.ass"', source)
        self.assertNotIn('mux_video_audio(\n        "topic_base.mp4"', source)

    def test_outro_helpers_are_exposed_without_eager_image_or_video_work(self):
        self.assertTrue(callable(create_outro_frame))
        self.assertTrue(callable(create_outro_video))

    def test_topic_bridge_keeps_both_hosts_inside_safe_frame_and_away_from_title(self):
        for width, height in ((1920, 1080), (1280, 720), (1080, 1920)):
            avatar_size, _avatar_y, positions = _topic_bridge_avatar_layout(width, height)
            margin = int(width * 0.055)
            title_right = int(width * 0.105) + int(width * 0.46)
            self.assertEqual(len(positions), 2)
            self.assertGreaterEqual(positions[0], title_right)
            self.assertGreaterEqual(positions[0], 0)
            self.assertLessEqual(positions[1] + avatar_size, width - margin)

    def test_cinematic_topic_bridge_and_vertical_outro_keep_motion(self):
        bridge_source = inspect.getsource(create_topic_bridge_video)
        short_outro_source = inspect.getsource(create_short_outro_video)
        self.assertIn("_topic_bridge_avatar_layout(width, height)", bridge_source)
        self.assertIn("drawbox=x=", bridge_source)
        self.assertIn("zoompan=z=", bridge_source)
        self.assertIn("zoompan=z=", short_outro_source)
        self.assertIn("drawbox=x=", short_outro_source)

    def test_outro_video_uses_full_hd_ffmpeg_render_and_dynamic_fade(self):
        with patch("media.branding.subprocess.run") as run:
            create_outro_video(12, 1920, 1080, 24, "20")

        command = run.call_args.args[0]
        video_filter = command[command.index("-vf") + 1]
        self.assertIn("scale=1920:1080:flags=lanczos", video_filter)
        self.assertIn("fade=t=in:st=0:d=1", video_filter)
        self.assertIn("fade=t=out:st=10:d=2", video_filter)
        self.assertEqual(command[-1], "outro.mp4")
        self.assertTrue(run.call_args.kwargs["check"])


class AvatarModuleTests(unittest.TestCase):
    def test_main_story_and_tutorial_share_one_landscape_host_compositor(self):
        from pathlib import Path

        main_renderer = Path("media/main_renderer.py").read_text(encoding="utf-8")
        media_engine = Path("media_engine.py").read_text(encoding="utf-8")
        minimal_story = Path("build_minimal_story.py").read_text(encoding="utf-8")
        tutorial_compositor = Path("media/avatar_compositor.py").read_text(encoding="utf-8")
        self.assertIn('dependencies["mux_speaker_avatars"]', main_renderer)
        self.assertIn("_mux_speaker_avatars_impl", media_engine)
        self.assertIn("_mux_speaker_avatars(", minimal_story)
        self.assertIn("return mux_speaker_avatars(", tutorial_compositor)
        import ast
        tree = ast.parse(minimal_story)
        story_mux = next(
            ast.get_source_segment(minimal_story, node)
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_mux_story_avatars"
        )
        self.assertNotIn("cat_idle", main_renderer)
        self.assertNotIn("cat_idle", story_mux)

    def test_vertical_host_compositor_uses_shared_timeline_and_portrait_layout(self):
        assets = {
            "cat_idle": "cat_idle.png",
            "cat_speaking": "cat_talk.png",
            "dog_idle": "dog_idle.png",
            "dog_speaking": "dog_talk.png",
        }
        with patch("media.avatar_compositor.os.path.exists", return_value=False), patch(
            "media.avatar_compositor.subprocess.run",
            return_value=__import__("types").SimpleNamespace(
                returncode=0, args=["ffmpeg"], stdout="", stderr=""
            ),
        ) as run:
            output = mux_vertical_speaker_avatars(
                "short_visual.mp4", "short_final.mp4",
                {"F": [(1, 2)], "M": [(3, 4)]}, 8,
                create_speaker_avatars=lambda _videos: assets,
                video_fps=24, video_crf="20",
                video_width=1080, video_height=1920,
                subtitle_path="short.ass",
            )

        command = run.call_args.args[0]
        graph = command[command.index("-filter_complex") + 1]
        # 2026-12-13：底部 20% 裁切＋補底色已移除（它毀掉 Hook 卡免責行、
        # 投影片底部等所有底部內容）。濾鏡不得再含 crop／pad，字幕與頭像仍在。
        self.assertNotIn("crop=iw:trunc(ih*0.8", graph)
        self.assertNotIn("pad=iw:ih*1.25", graph)
        self.assertIn("short.ass", graph)
        self.assertIn("overlay=x=27:y=1573", graph)
        self.assertIn("overlay=x=743:y=1573", graph)
        self.assertIn("between(t,1.000000,2.000000)", graph)
        self.assertIn("between(t,3.000000,4.000000)", graph)
        self.assertEqual(command[-1], "short_final.mp4")
        self.assertEqual(output, "short_final.mp4")

    def test_shared_host_compositor_uses_speaker_intervals_and_configurable_subtitles(self):
        assets = {
            "cat_idle": "cat_idle.png",
            "cat_speaking": "cat_talk.png",
            "dog_idle": "dog_idle.png",
            "dog_speaking": "dog_talk.png",
        }
        with patch("media.avatar_compositor.os.path.exists", return_value=False), patch(
            "media.avatar_compositor.verify_media_output", return_value=8.0
        ), patch("media.avatar_compositor.subprocess.run") as run:
            output = mux_speaker_avatars(
                "base.mp4", "voice.mp3", "final.mp4",
                {"F": [(2, 4)], "M": [(5, 6)]},
                1, 8,
                create_speaker_avatars=lambda _videos: assets,
                video_fps=24,
                video_crf="20",
                subtitle_path="custom.ass",
            )

        command = run.call_args.args[0]
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("custom.ass", graph)
        # 2026-12-13：底部 20% 裁切＋補底色已移除（它毀掉 Hook 卡免責行、
        # 投影片底部等所有底部內容）。濾鏡不得再含 crop／pad，字幕與頭像仍在。
        self.assertNotIn("crop=iw:trunc(ih*0.8", graph)
        self.assertNotIn("pad=iw:ih*1.25", graph)
        # 主持人放大到 310px（2026-12-22 日報：214px 太小）：
        # 底邊留 8px（y=1080-310-8=762），左右邊距 24px，
        # dog x=1920-310-24=1586，不遮中央字幕。
        self.assertIn("overlay=x=24:y=762", graph)
        self.assertIn("overlay=x=1586:y=762", graph)
        self.assertIn("scale=310:310,format=rgba[cat_idle_scaled]", graph)
        self.assertIn("scale=310:310,format=rgba[dog_idle_scaled]", graph)
        self.assertIn("[cat_talk_scaled]", graph)
        self.assertIn("[dog_talk_scaled]", graph)
        self.assertIn("between(t,2.000000,4.000000)", graph)
        self.assertIn("between(t,5.000000,6.000000)", graph)
        self.assertIn("overlay=x=24", graph)
        self.assertIn("overlay=x=1586", graph)
        self.assertEqual(command[-1], "final.mp4")
        self.assertEqual(output, "final.mp4")
        self.assertTrue(run.call_args.kwargs["check"])

    def test_avatar_generator_is_exposed_without_eager_image_dependency(self):
        self.assertTrue(callable(create_speaker_avatars))


    def test_landscape_host_compositor_uses_shocked_clips_only_in_scheduled_intervals(self):
        assets = {
            "cat_idle": "cat_idle.png",
            "cat_speaking": "cat_talk.png",
            "dog_idle": "dog_idle.png",
            "dog_speaking": "dog_talk.png",
            "circle_mask": "speaker_circle_mask.png",
        }
        with patch("media.avatar_compositor.os.path.exists", return_value=False), patch(
            "media.avatar_compositor.os.path.isfile", return_value=True
        ), patch(
            "media.avatar_compositor.verify_media_output", return_value=6.0
        ), patch("media.avatar_compositor.subprocess.run") as run:
            mux_speaker_avatars(
                "base.mp4", "voice.mp3", "final.mp4",
                {"F": [(0, 3)], "M": [(3, 6)]}, 0, 6,
                create_speaker_avatars=lambda _videos: assets,
                video_fps=24, video_crf="20", subtitle_path="subs.ass",
                reaction_intervals={
                    "cat": [{"start": 0.5, "end": 2.5}],
                    "dog": [{"start": 3.5, "end": 5.5}],
                    "cat_nod_smug": [{"start": 4.0, "end": 5.8}],
                },
            )
        command = run.call_args.args[0]
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("cat_shocked_react.mp4", command)
        self.assertIn("dog_shocked_react.mp4", command)
        self.assertIn("cat_think_nod_smug_ez.mp4", command)
        self.assertIn("between(t,4.000000,5.800000)", graph)
        self.assertIn("setpts=PTS-STARTPTS+4.000000/TB", graph)
        self.assertIn("alphamerge[cat_nod_smug_circle_0]", graph)
        self.assertIn("between(t,0.500000,2.500000)", graph)
        self.assertIn("between(t,3.500000,5.500000)", graph)
        self.assertIn("alphamerge[cat_reaction_circle]", graph)
        self.assertIn("alphamerge[dog_reaction_circle]", graph)

    def test_landscape_host_compositor_animates_reaction_when_no_reaction_video_exists(self):
        assets = {
            "cat_idle": "cat_idle.png", "cat_speaking": "cat_talk.png",
            "dog_idle": "dog_idle.png", "dog_speaking": "dog_talk.png",
            "circle_mask": "speaker_circle_mask.png",
        }
        with patch("media.avatar_compositor.os.path.exists", return_value=False), patch(
            "media.avatar_compositor.os.path.isfile", return_value=False
        ), patch("media.avatar_compositor.verify_media_output", return_value=5.0), patch(
            "media.avatar_compositor.subprocess.run"
        ) as run:
            mux_speaker_avatars(
                "base.mp4", "voice.mp3", "final.mp4",
                {"F": [(0, 3)], "M": [(3, 5)]}, 0, 5,
                create_speaker_avatars=lambda _videos: assets,
                video_fps=24, video_crf="20", subtitle_path="subs.ass",
                reaction_intervals={
                    "cat": [{"start": 0.5, "end": 2.5}],
                    "dog": [{"start": 3.5, "end": 4.8}],
                },
            )
        graph = run.call_args.args[0][run.call_args.args[0].index("-filter_complex") + 1]
        self.assertIn("[cat_reaction_pulse]", graph)
        self.assertIn("[dog_reaction_pulse]", graph)
        self.assertIn("abs(sin(2*PI*2.7*t))", graph)
        self.assertIn("sin(2*PI*4*t)", graph)

    def test_vertical_host_compositor_animates_reaction_when_no_reaction_video_exists(self):
        assets = {
            "cat_idle": "cat_idle.png", "cat_speaking": "cat_talk.png",
            "dog_idle": "dog_idle.png", "dog_speaking": "dog_talk.png",
            "circle_mask": "speaker_circle_mask.png",
        }
        with patch("media.avatar_compositor.os.path.exists", return_value=False), patch(
            "media.avatar_compositor.os.path.isfile", return_value=False
        ), patch(
            "media.avatar_compositor.subprocess.run",
            return_value=__import__("types").SimpleNamespace(
                returncode=0, args=["ffmpeg"], stdout="", stderr=""
            ),
        ) as run:
            mux_vertical_speaker_avatars(
                "short_visual.mp4", "short_final.mp4",
                {"F": [(0, 4)], "M": [(4, 8)]}, 8,
                create_speaker_avatars=lambda _videos: assets,
                video_fps=24, video_crf="20",
                video_width=1080, video_height=1920,
                reaction_intervals={
                    "cat": [{"start": 1, "end": 3}],
                    "dog": [{"start": 5, "end": 7}],
                    "cat_nod_smug": [{"start": 2, "end": 4.5}],
                },
            )
        graph = run.call_args.args[0][run.call_args.args[0].index("-filter_complex") + 1]
        # The clip is deliberately marked unavailable in this test. The
        # compositor must skip it safely and retain the existing pulse fallback.
        self.assertNotIn("cat_think_nod_smug_ez.mp4", run.call_args.args[0])
        self.assertNotIn("cat_nod_smug", graph)
        self.assertIn("[cat_pulse]", graph)
        self.assertIn("[dog_pulse]", graph)
        self.assertIn("abs(sin(2*PI*2.7*t))", graph)
    def test_vertical_host_compositor_supports_contextual_reaction_video_overlays(self):
        assets = {
            "cat_idle": "cat_idle.png",
            "cat_speaking": "cat_talk.png",
            "dog_idle": "dog_idle.png",
            "dog_speaking": "dog_talk.png",
            "circle_mask": "speaker_circle_mask.png",
        }
        with patch("media.avatar_compositor.os.path.exists", return_value=False), patch(
            "media.avatar_compositor.os.path.isfile", return_value=True
        ), patch(
            "media.avatar_compositor.subprocess.run",
            return_value=__import__("types").SimpleNamespace(
                returncode=0, args=["ffmpeg"], stdout="", stderr=""
            ),
        ) as run:
            mux_vertical_speaker_avatars(
                "short_visual.mp4", "short_final.mp4",
                {"F": [(0, 4)], "M": [(4, 8)]}, 8,
                create_speaker_avatars=lambda _videos: assets,
                video_fps=24, video_crf="20",
                video_width=1080, video_height=1920,
                reaction_intervals={
                    "cat": [{"start": 1, "end": 3}],
                    "dog": [{"start": 5, "end": 7}],
                    "cat_nod_smug": [{"start": 2, "end": 4.5}],
                },
            )
        command = run.call_args.args[0]
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("cat_think_nod_smug_ez.mp4", command)
        self.assertIn("between(t,2.000000,4.500000)", graph)
        self.assertIn("alphamerge[cat_nod_smug_circle_0]", graph)
        self.assertIn("cat_shocked_react.mp4", command)
        self.assertIn("dog_shocked_react.mp4", command)
        self.assertIn("between(t,1.000000,3.000000)", graph)
        self.assertIn("between(t,5.000000,7.000000)", graph)
        self.assertIn("[cat_reaction_src][cat_reaction_mask]alphamerge[cat_reaction]", graph)
        self.assertIn("[dog_reaction_src][dog_reaction_mask]alphamerge[dog_reaction]", graph)


class AudioModuleTests(unittest.TestCase):
    def test_builtin_audio_samples_are_generated(self):
        ambient, ambient_rate = _ambient_pad_samples()
        chime, chime_rate = _chime_samples()
        self.assertTrue(ambient)
        self.assertTrue(chime)
        self.assertEqual(ambient_rate, 22050)
        self.assertEqual(chime_rate, 44100)


class SubtitleModuleTests(unittest.TestCase):
    def test_ass_time_format(self):
        self.assertEqual(fmt_ass_t(3661.25), "1:01:01.25")

    def test_visual_width_and_short_line_splitting(self):
        self.assertEqual(short_subtitle_visual_width("BTC"), 1.5)
        chunks = split_short_subtitle_text("比特幣價格大幅下跌，市場情緒轉弱。")
        self.assertTrue(chunks)
        self.assertTrue(all(short_subtitle_visual_width(text) <= 15.5 for text, _scale in chunks))
        self.assertTrue(all(not re.search(r"[，,、。！？!?；;：:…]", text) for text, _scale in chunks))
        clause_chunks = split_short_subtitle_text("第一段，第二段。第三段！")
        visible = "".join(text for text, _scale in clause_chunks)
        self.assertEqual(visible, "第一段第二段第三段")
        numeric_chunks = split_short_subtitle_text("價格 1,250.75 美元，漲幅 2.5%")
        numeric_visible = "".join(text for text, _scale in numeric_chunks)
        # Full-width comma is a numeric grouping separator here and must remain
        # attached to the complete value rather than becoming a caption break.
        self.assertIn("1，250.75", numeric_visible)
        self.assertIn("2.5%", numeric_visible)

        grouped_chunks = split_short_subtitle_text("數值 570 ， 332 美元")
        grouped_visible = "".join(text for text, _scale in grouped_chunks)
        self.assertIn("570，332", grouped_visible)
        self.assertFalse(any(
            text.endswith("570") or text.startswith("332")
            for text, _scale in grouped_chunks
        ))

    def test_highlight_and_reveal_timestamps(self):
        self.assertIn('<span class="hl">$60,000</span>', highlight_key_numbers("BTC 價格 $60,000"))
        self.assertEqual(_resolve_reveal_timestamps([0.1, 0.4, 0.9], 2, 1.0), [0.1, 0.9])


class StorySubtitleModuleTests(unittest.TestCase):
    def test_story_ass_time_format(self):
        self.assertEqual(story_fmt_ass(3661.25), "1:01:01.25")

    def test_story_subtitle_cleanup_preserves_decimal_and_percent(self):
        class PresentationStub:
            @staticmethod
            def sanitize_text(value):
                return value

            @staticmethod
            def strip_bracket_tags(value):
                return value

        cleaned = clean_subtitle_text(
            "BTC 價格 1.25 美元，跌幅 27.53%！", PresentationStub
        )
        self.assertEqual(cleaned, "BTC 價格 1.25 美元 跌幅 27.53%")


class ThumbnailModuleTests(unittest.TestCase):
    def test_mini_story_thumbnail_selects_existing_topic_matched_image(self):
        from PIL import Image
        from media.story_thumbnail import select_story_thumbnail_image
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            bitcoin = os.path.join(directory, "bitcoin.jpg")
            unrelated = os.path.join(directory, "unrelated.jpg")
            Image.new("RGB", (800, 450), "#aa8833").save(bitcoin)
            Image.new("RGB", (800, 450), "#3388aa").save(unrelated)
            catalog = [
                {"asset_key": "btc", "media_type": "image", "relative_path": "bitcoin.jpg"},
                {"asset_key": "other", "media_type": "image", "relative_path": "unrelated.jpg"},
            ]
            manifest = [
                {"asset_type": "image", "asset_key": "btc", "search_query": "bitcoin golden coin blockchain"},
                {"asset_type": "image", "asset_key": "other", "search_query": "tropical beach sunset"},
            ]
            story = {"slides": [
                {"visual_query": "bitcoin golden coin blockchain technology"},
            ]}
            selected = select_story_thumbnail_image(story, manifest, catalog, directory)
            self.assertEqual(selected, bitcoin)

    def test_mini_story_thumbnail_uses_no_unmatched_or_missing_image(self):
        from media.story_thumbnail import select_story_thumbnail_image

        story = {"slides": [{"visual_query": "quantum computing laboratory"}]}
        manifest = [
            {"asset_type": "image", "asset_key": "x", "search_query": "beach ocean"},
        ]
        catalog = [{
            "asset_key": "x", "media_type": "image",
            "relative_path": "not-present.jpg",
        }]
        self.assertIsNone(select_story_thumbnail_image(story, manifest, catalog, "."))

    def test_mini_story_thumbnail_photo_is_cropped_to_canvas(self):
        from PIL import Image
        from media.story_thumbnail import compose_thumbnail_background
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "photo.jpg")
            Image.new("RGB", (400, 900), "#ffffff").save(path)
            canvas = Image.new("RGB", (1280, 720), "#000000")
            result = compose_thumbnail_background(canvas, path, darken=0.4)
            self.assertEqual(result.size, (1280, 720))
            self.assertLess(sum(result.getpixel((640, 360))), 765)

    def test_mini_story_thumbnail_text_fits_measured_safe_area_without_loss(self):
        from PIL import Image, ImageDraw
        from media.story_thumbnail import fit_thumbnail_text, centered_text_position

        image = Image.new("RGB", (1280, 720), "#000000")
        draw = ImageDraw.Draw(image)
        # Use a predictable runner-provided Latin font: this test verifies
        # measured layout and clipping, not the production CJK font install.
        font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        self.assertTrue(os.path.isfile(font_path))
        source = "Bitcoin store of value? What if BTC fell to zero?"
        font, lines = fit_thumbnail_text(
            source, font_path, draw,
            max_width=1088, max_height=300,
            preferred_size=96, min_size=30,
        )
        self.assertEqual("".join(lines), source)
        for line in lines:
            x, y = centered_text_position(draw, line, font, 1280, 100)
            bbox = draw.textbbox((x, y), line, font=font)
            self.assertGreaterEqual(bbox[0], 0)
            self.assertLessEqual(bbox[2], 1280)
            self.assertLessEqual(bbox[2] - bbox[0], 1088)

    def test_mini_story_thumbnail_never_splits_negation_pairs(self):
        from PIL import Image, ImageDraw
        from media.story_thumbnail import fit_thumbnail_text

        font_path = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
        if not os.path.isfile(font_path):
            self.skipTest("Noto CJK test font unavailable")
        image = Image.new("RGB", (1280, 720), "#000000")
        draw = ImageDraw.Draw(image)
        source = "先分清楚：MVRV 是溫度計，不是水晶球"
        font, lines = fit_thumbnail_text(
            source, font_path, draw,
            max_width=500, max_height=600,
            preferred_size=96, min_size=30,
        )
        self.assertEqual("".join(lines), source)
        self.assertGreater(len(lines), 1)
        for first, second in zip(lines, lines[1:]):
            self.assertFalse(
                first.endswith("不") and second.startswith("是"),
                f"「不是」被拆散：{lines!r}",
            )

    def test_mini_story_thumbnail_includes_host_avatars(self):
        import build_minimal_story
        import media_engine
        from PIL import Image

        # 縮圖要畫文字，需要系統字型；語法檢查環境沒有 Noto 字型時跳過，
        # 正式渲染環境（production container 有 Noto CJK）仍會跑這支測試。
        try:
            media_engine.get_system_font_path()
        except RuntimeError:
            self.skipTest("沒有可用的系統字型，無法渲染縮圖文字")

        story = {
            "topic_title": "MVRV 估值溫度計：市值除以實現市值，到底在量什麼？",
            "slides": [{"big": "先分清楚：MVRV 是溫度計，不是水晶球"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            os.chdir(directory)
            try:
                Image.new("RGB", (200, 200), (220, 40, 40)).save("cat_single.png")
                Image.new("RGB", (200, 200), (40, 180, 60)).save("dog_single.png")
                build_minimal_story.create_thumbnail(story)
                output = os.path.join(directory, "story_thumb.jpg")
                self.assertTrue(os.path.isfile(output))
                with Image.open(output) as thumb:
                    self.assertEqual(thumb.size, (1280, 720))
                    cat = thumb.getpixel((99, 621))
                    dog = thumb.getpixel((1181, 621))
                # Avatar centers must show the host art, not the dark backdrop.
                self.assertGreater(cat[0], 150)
                self.assertGreater(dog[1], 120)
            finally:
                os.chdir(previous)

    def test_cjk_hook_fitting(self):
        self.assertEqual(_fit_cjk_hook("比特幣市場觀察今天", "備用標題"), "比特幣市場觀察今天")
        self.assertEqual(_fit_cjk_hook("BTC", "備用標題"), "備用標題")

    def test_daily_thumbnail_hook_prefers_topic_and_ignores_market_badge_values(self):
        self.assertEqual(
            _daily_thumb_hook(
                {"fng_num": 20, "btc_pct": -4},
                {"video_title": "BTC ETF 資金流出：市場轉向了嗎？"},
            ),
            "BTCETF資金流出市場轉向了嗎",
        )
        self.assertEqual(
            _daily_thumb_hook({}, {"topic_title": "量子威脅下的比特幣安全升級"}),
            "量子威脅下的比特幣安全升級",
        )


class TTSModuleTests(unittest.TestCase):
    def test_ssml_document_uses_presentation_builder(self):
        self.assertEqual(_ssml_document("BTC", lambda value: value.upper()), "<speak>BTC</speak>")

    def test_long_ssml_is_split_below_provider_limit(self):
        chunks = _split_tts_text("比特幣" * 3000, lambda value: value)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(("<speak>" + chunk + "</speak>").encode("utf-8")) <= 4500 for chunk in chunks))

    def test_ssml_changes_prosody_for_serious_and_excited_paragraphs(self):
        ssml = build_ssml_inner("[serious]這項風險不能忽略。\n[excited]數據突破歷史新高！")
        # Mo 2026-12-15 定版：禁逐句 pitch/rate，情緒只留停頓差異
        # （serious 180ms、excited 90ms），統一語速自然停頓。
        self.assertNotIn("pitch=", ssml)
        self.assertNotIn('rate="', ssml)
        self.assertNotIn("<prosody", ssml)
        self.assertIn('<break time="180ms"/>', ssml)
        self.assertIn('<break time="90ms"/>', ssml)
        self.assertNotIn("[serious]", ssml)
        self.assertNotIn("[excited]", ssml)

    def test_ssml_detects_emotion_per_sentence_without_manual_tags(self):
        ssml = build_ssml_inner("這項風險不能忽略。價格突破歷史新高！")
        # 無標記仍逐句推斷情緒，但只反映在停頓（180ms→90ms），
        # 不得輸出 pitch/rate（Mo 定版）。
        self.assertNotIn("pitch=", ssml)
        self.assertNotIn('rate="', ssml)
        self.assertLess(
            ssml.index('<break time="180ms"/>'),
            ssml.index('<break time="90ms"/>'),
        )

    def test_ssml_switches_explicit_emotion_markers_mid_paragraph(self):
        ssml = build_ssml_inner(
            "[serious]這項風險不能忽略。[excited]但接下來的數據令人驚訝！"
        )
        # 段中切換情緒只切換停頓長度，不切換 pitch/rate（Mo 定版）。
        serious = '<break time="180ms"/>'
        excited = '<break time="90ms"/>'
        self.assertEqual(ssml.count(serious), 1)
        self.assertEqual(ssml.count(excited), 1)
        self.assertLess(ssml.index(serious), ssml.index(excited))
        self.assertNotIn("pitch=", ssml)
        self.assertNotIn("[serious]", ssml)
        self.assertNotIn("[excited]", ssml)

    def test_ssml_explicit_emotion_persists_until_next_marker(self):
        ssml = build_ssml_inner(
            "[serious]第一句說明風險。第二句補充風險。"
            "[debate]第三句提出質疑？"
        )
        # 明確標記持續到下一個標記：兩句 serious 停頓 180ms，
        # 切到 debate 後停頓 100ms；全程無 pitch/rate（Mo 定版）。
        self.assertEqual(ssml.count('<break time="180ms"/>'), 2)
        self.assertEqual(ssml.count('<break time="100ms"/>'), 1)
        self.assertNotIn("pitch=", ssml)
        self.assertNotIn('rate="', ssml)

    def test_ssml_infers_emotion_after_explicit_marker_scope_ends_only_on_new_tag(self):
        ssml = build_ssml_inner(
            "[serious]風險不能忽略。[excited]數據突破新高！"
        )
        self.assertIn("不能忽略", ssml)
        self.assertIn("突破新高", ssml)


class FinalizationModuleTests(unittest.TestCase):
    def test_shared_mux_uses_standard_encoding_and_verifies_output(self):
        with patch("media.ffmpeg_utils.subprocess.run") as run, patch(
            "media.ffmpeg_utils.verify_media_output", return_value=12.0
        ) as verify:
            duration = mux_video_audio(
                "visual.mp4", "voice.mp3", "final.mp4",
                video_filter="ass=subs.ass",
                fps=30, crf="21", preset="fast",
                audio_bitrate="160k",
                movflags="+faststart",
                expected_duration=12.0,
                tolerance=0.5,
            )

        command = run.call_args.args[0]
        self.assertIn("-vf", command)
        self.assertEqual(command[command.index("-vf") + 1], "ass=subs.ass")
        self.assertIn("libx264", command)
        self.assertIn("yuv420p", command)
        self.assertIn("aac", command)
        self.assertEqual(command[-1], "final.mp4")
        self.assertTrue(run.call_args.kwargs["check"])
        verify.assert_called_once_with(
            "final.mp4", expected_duration=12.0,
            tolerance=0.5, require_audio=True,
        )
        self.assertEqual(duration, 12.0)

    def test_all_programs_use_shared_output_validation(self):
        from pathlib import Path

        daily = Path("build_and_upload.py").read_text(encoding="utf-8")
        minimal = Path("build_minimal_story.py").read_text(encoding="utf-8")
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        tutorial = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        for source in (daily, minimal, special):
            self.assertIn("verify_media_output", source)
        self.assertIn("production_core.finalize_narrated_output(", tutorial)
        self.assertNotIn("verify_media_output(", tutorial)

    def test_program_video_concatenation_uses_shared_concat_service(self):
        from pathlib import Path

        daily = Path("media/main_renderer.py").read_text(encoding="utf-8")
        minimal = Path("build_minimal_story.py").read_text(encoding="utf-8")
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        tutorial = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        self.assertIn("production_core.assemble_audio_segments(", daily)
        self.assertIn("core.assemble_audio_segments(", minimal)
        self.assertIn("production_core.assemble_audio_segments(", special)
        self.assertIn("production_core.assemble_audio_segments(", tutorial)


class TimelineModuleTests(unittest.TestCase):
    def test_narration_timeline_owns_absolute_cursor_elapsed_time_and_speakers(self):
        timeline = NarrationTimeline(start_time=10.0)
        first = timeline.append("女", 1.25)
        second = timeline.append("M", 2.75)
        self.assertEqual(first, (10.0, 11.25))
        self.assertEqual(second, (11.25, 14.0))
        self.assertEqual(timeline.cursor, 14.0)
        self.assertEqual(timeline.elapsed, 4.0)
        self.assertEqual(timeline.speaker_intervals["F"], [(10.0, 11.25)])
        self.assertEqual(timeline.speaker_intervals["M"], [(11.25, 14.0)])

    def test_narration_timeline_appends_card_groups_atomically(self):
        timeline = NarrationTimeline(start_time=5.0)
        group = timeline.append_group([("女", 1.25), ("男", 2.75)])
        self.assertEqual(group["start"], 5.0)
        self.assertEqual(group["end"], 9.0)
        self.assertEqual(group["segments"], [(5.0, 6.25), (6.25, 9.0)])
        self.assertEqual(timeline.speaker_intervals["F"], [(5.0, 6.25)])
        self.assertEqual(timeline.speaker_intervals["M"], [(6.25, 9.0)])

        with self.assertRaisesRegex(ValueError, "must be positive"):
            timeline.append_group([("女", 1.0), ("男", 0.0)])
        self.assertEqual(timeline.cursor, 9.0)

    def test_narration_timeline_rejects_empty_group(self):
        timeline = NarrationTimeline()
        with self.assertRaisesRegex(ValueError, "at least one segment"):
            timeline.append_group([])
        self.assertEqual(timeline.cursor, 0.0)

    def test_narration_timeline_advance_supports_non_speaker_audio_segments(self):
        timeline = NarrationTimeline(start_time=2.0)
        self.assertEqual(timeline.advance(1.5), (2.0, 3.5))
        self.assertEqual(timeline.append("女", 0.5), (3.5, 4.0))
        self.assertEqual(timeline.cursor, 4.0)
        self.assertEqual(timeline.elapsed, 2.0)
        self.assertEqual(timeline.speaker_intervals["F"], [(3.5, 4.0)])

    def test_daily_shorts_speaker_timeline_uses_shared_narration_clock(self):
        segments = [
            (0, "f.mp3", "貓說話", 1.25),
            (1, "m.mp3", "狗說話", 2.0),
        ]
        dialogues = [("女", "貓說話"), ("男", "狗說話")]
        result = _build_short_speaker_timeline(segments, dialogues)
        self.assertEqual(
            result,
            [
                {"start": 0.0, "end": 1.25, "speaker": "cat", "label": "以太喵"},
                {"start": 1.25, "end": 3.25, "speaker": "dog", "label": "比特汪"},
            ],
        )

    def test_narration_timeline_rejects_non_positive_tts_duration(self):
        timeline = NarrationTimeline()
        with self.assertRaisesRegex(ValueError, "must be positive"):
            timeline.append("男", 0)

    def test_speaker_interval_builder_normalizes_roles_and_merges_adjacent_segments(self):
        intervals = {"F": [], "M": []}
        append_speaker_interval(intervals, "女", 0.0, 1.0)
        append_speaker_interval(intervals, "F", 1.0, 2.0)
        append_speaker_interval(intervals, "男", 2.0, 3.0)
        self.assertEqual(intervals["F"], [(0.0, 2.0)])
        self.assertEqual(intervals["M"], [(2.0, 3.0)])

    def test_speaker_interval_rebase_clips_and_shifts_to_new_short_clock(self):
        source = {"F": [(0.0, 2.0)], "M": [(1.0, 1.5)]}
        rebased = rebase_speaker_intervals(source, 0.5, 1.5, 3.0)
        self.assertEqual(rebased["F"], [(3.0, 4.0)])
        self.assertEqual(rebased["M"], [(3.5, 4.0)])
        self.assertEqual(
            speaker_interval_expression(rebased["F"]),
            "between(t,3.000000,4.000000)",
        )

    def test_renderers_use_the_canonical_speaker_timeline(self):
        from pathlib import Path

        daily = Path("media/main_renderer.py").read_text(encoding="utf-8")
        minimal = Path("build_minimal_story.py").read_text(encoding="utf-8")
        tutorial = Path("media/tutorial_episode.py").read_text(encoding="utf-8")
        compositor = Path("media/avatar_compositor.py").read_text(encoding="utf-8")
        self.assertIn("NarrationTimeline", daily)
        self.assertIn("NarrationTimeline", minimal)
        self.assertIn("rebase_speaker_intervals", minimal)
        self.assertIn("NarrationTimeline", tutorial)
        self.assertIn("speaker_interval_expression", compositor)

    def test_extract_dialogues_and_slide_anchors(self):
        script = "男：[SLIDE_1] 比特幣市場觀察\n女：[SLIDE_2] 風險仍然存在"
        dialogues, anchors = extract_dialogues_and_slide_anchors(script, 2)
        self.assertEqual(len(dialogues), 2)
        self.assertNotIn("[SLIDE_1]", dialogues[0][1])
        self.assertEqual(anchors[1], 0.0)
        self.assertEqual(anchors[2], 1.0)

    def test_inline_speaker_labels_split_before_tts_and_subtitles(self):
        script = "男：這段先說明。女：沒錯，接著補充。男：最後下結論。"
        dialogues, _anchors = extract_dialogues_and_slide_anchors(script, 1)
        self.assertEqual(
            dialogues,
            [("男", "這段先說明。"), ("女", "沒錯，接著補充。"), ("男", "最後下結論。")],
        )
        self.assertFalse(any(re.search(r"^(?:男|女)[：:]", text) for _role, text in dialogues))

    def test_caption_cleanup_removes_leading_speaker_labels(self):
        self.assertEqual(clean_caption_text("女：沒錯，這是重點。"), "沒錯 這是重點")
        self.assertEqual(clean_caption_text("男:這是結論。"), "這是結論")

    def test_calculate_slide_durations(self):
        durations = calculate_slide_durations(
            {1: 0.0, 2: 10.0},
            speech_duration=20.0,
            video_intro_duration=0.0,
            slide_count=2,
            outro_pause=0.0,
        )
        self.assertEqual(durations, [10.0, 10.0])

    def test_daily_final_slide_keeps_a_readable_closing_hold(self):
        durations = calculate_slide_durations(
            {1: 0.0, 2: 18.29},
            speech_duration=20.0,
            video_intro_duration=0.0,
            slide_count=2,
            outro_pause=2.5,
        )
        self.assertEqual(durations[0], 18.29)
        self.assertAlmostEqual(durations[1], 4.21, places=7)

    def test_compute_slide_reveal_timestamps(self):
        results = [(0, "a.mp3", "第一句", 2.0), (1, "b.mp3", "第二句", 2.0)]
        slides = [
            {"_body_timeline": [{"dialogue_index": 0}]},
            {"_body_timeline": [{"dialogue_index": 1}]},
        ]
        reveals = compute_slide_reveal_timestamps(
            results, {1: 0.0, 2: 1.0}, 2, visual_slides=slides
        )
        self.assertEqual(reveals[1], [0.0])
        self.assertEqual(reveals[2], [0.0])

    def test_slide_reveals_never_exceed_the_page_narration_window(self):
        results = [
            (0, "a.mp3", "第一句", 2.0),
            (1, "b.mp3", "第二句", 2.0),
        ]
        slides = [
            {
                "_body_timeline": [
                    {"dialogue_index": 1, "fragment_index": index, "fragment_count": 5}
                    for index in range(5)
                ]
            },
            {"_body_timeline": [{"dialogue_index": 1}]},
        ]
        reveals = compute_slide_reveal_timestamps(
            results, {1: 0.0, 2: 1.0}, 2, visual_slides=slides
        )
        self.assertEqual(reveals[1][0], 0.0)
        self.assertTrue(all(0.0 <= stamp <= 2.0 for stamp in reveals[1]))
        self.assertEqual(reveals[1], sorted(reveals[1]))
        self.assertEqual(reveals[1][-1], 2.0)

    def test_fractional_slide_anchor_limits_reveals_to_remaining_speech(self):
        results = [
            (0, "a.mp3", "第一句", 4.0),
            (1, "b.mp3", "第二句", 4.0),
        ]
        slides = [
            {"_body_timeline": [{"dialogue_index": 0}]},
            {
                "_body_timeline": [
                    {"dialogue_index": 0, "fragment_index": 2, "fragment_count": 4},
                    {"dialogue_index": 1, "fragment_index": 3, "fragment_count": 4},
                ]
            },
        ]
        reveals = compute_slide_reveal_timestamps(
            results, {1: 0.0, 2: 0.5}, 2, visual_slides=slides
        )
        self.assertEqual(reveals[2][0], 0.0)
        self.assertTrue(all(0.0 <= stamp <= 6.0 for stamp in reveals[2]))
        self.assertEqual(reveals[2], sorted(reveals[2]))

    def test_distribute_reveal_uses_spoken_text_and_tts_duration(self):
        # 第 i 個重點在口播進度 i/n 上畫面：第一個在頁首立即出現，
        # 長頁開頭不再只有標題的空畫面（新手第3堂正式版自檢）。
        timestamps = distribute_reveal_timestamps(
            2, 10.0, [("aaaa", 4.0), ("bbbb", 6.0)]
        )
        self.assertEqual(timestamps, [0.05, 4.0])

    def test_distribute_reveal_has_even_fallback_without_segments(self):
        self.assertEqual(distribute_reveal_timestamps(3, 9.0), [0.0, 3.0, 6.0])
        self.assertEqual(distribute_reveal_timestamps(0, 9.0), [])
        self.assertEqual(distribute_reveal_timestamps(3, 0.0), [])

    def test_ffmpeg_path_is_escaped(self):
        escaped = escape_filter_path("folder/a:b'c.mp4")
        self.assertIn("\\:", escaped)
        self.assertIn("\\'", escaped)

    def test_nonempty_file_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "clip.mp4")
            with open(path, "wb") as handle:
                handle.write(b"video")
            self.assertEqual(ensure_nonempty_file(path, "clip"), 5)
            empty = os.path.join(directory, "empty.mp4")
            open(empty, "wb").close()
            with self.assertRaises(RuntimeError):
                ensure_nonempty_file(empty, "empty")
            with self.assertRaises(FileNotFoundError):
                ensure_nonempty_file(os.path.join(directory, "missing.mp4"), "missing")


class FfmpegConcatManifestTests(unittest.TestCase):
    def test_manifest_uses_real_newlines_and_separate_duration_directives(self):
        with tempfile.TemporaryDirectory() as directory:
            first = os.path.join(directory, "story_p0.mp4")
            outro = os.path.join(directory, "outro.mp4")
            manifest = os.path.join(directory, "concat.txt")
            write_concat_manifest([(first, 12.5), (outro, 8.0)], manifest)
            with open(manifest, encoding="utf-8") as handle:
                content = handle.read()
            lines = content.splitlines()
            self.assertEqual(len(lines), 4)
            self.assertEqual(lines[0], f"file '{first}'")
            self.assertEqual(lines[1], "duration 12.500000000")
            self.assertEqual(lines[2], f"file '{outro}'")
            self.assertEqual(lines[3], "duration 8.000000000")
            self.assertNotIn("\\\\n", content)
            self.assertTrue(content.endswith("\n"))


if __name__ == "__main__":
    unittest.main()
