"""Tests for shared main/Shorts branding asset generation."""

import os
import tempfile
import unittest
from unittest.mock import patch

from media.branding import (
    build_intro_animation_filter,
    create_short_outro_video,
    create_topic_bridge_video,
    create_outro_video,
)
import media_engine
from PIL import ImageFont


class BrandingAssetTests(unittest.TestCase):
    def test_intro_animation_preserves_aspect_ratio_and_fits_safe_area(self):
        graph, geometry = build_intro_animation_filter(1920, 1080, 15, 24, 120)
        self.assertEqual(geometry, {"box": 594, "x": 662, "y": 54})
        self.assertIn("force_original_aspect_ratio=decrease", graph)
        self.assertIn("pad=594:594:(ow-iw)/2:(oh-ih)/2", graph)
        self.assertNotIn("crop=", graph)
        self.assertIn("overlay=662:54", graph)


    def test_topic_bridge_never_truncates_long_titles_or_subtitles(self):
        import inspect
        from media.branding import create_topic_bridge_video

        source = inspect.getsource(create_topic_bridge_video)
        # 第六輪：換行委派給 _wrap_text_balanced（數字不拆散、末行不留孤字），
        # 回傳全部行、不截斷；舊斷言 "return lines" 已隨重構失效，改驗機制本身。
        self.assertIn("_wrap_text_balanced", source)
        self.assertNotIn("return lines[:2]", source)
        self.assertIn("while len(subtitle_lines) > 3", source)
        self.assertNotIn("strip()[:48]", source)

    def test_intro_animation_fits_small_canvas_without_overflow(self):
        graph, geometry = build_intro_animation_filter(1280, 720, 12, 30, 90)
        self.assertLessEqual(geometry["x"] + geometry["box"], 1280)
        self.assertLessEqual(geometry["y"] + geometry["box"], 720)


    def test_intro_text_positions_leave_bottom_safe_margin(self):
        from media.branding import create_intro_frame

        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "intro.png")
            font_stub = ImageFont.load_default()
            with patch("PIL.ImageFont.truetype", return_value=font_stub):
                create_intro_frame(
                    1920, 1080, lambda: "/tmp/test-font.ttf",
                    title="幣看深潛", subtitle="以太喵 × 比特汪",
                    output_path=output,
                )
            self.assertTrue(os.path.isfile(output))
        import inspect
        source = inspect.getsource(create_intro_frame)
        self.assertIn("title_y=690", source)
        self.assertIn("subtitle_y=770", source)

    def test_daily_intro_callsite_keeps_text_and_decoration_above_lower_safe_band(self):
        from pathlib import Path

        source = (
            Path(__file__).resolve().parents[1] / "media" / "main_renderer.py"
        ).read_text(encoding="utf-8")
        self.assertIn("title_y=690, subtitle_y=770", source)
        self.assertNotIn("title_y=770, subtitle_y=850", source)
        self.assertIn('(1650, 840, 1860, 840)', source)
        self.assertNotIn('(1650, 1020, 1860, 1020)', source)

    def test_outro_keeps_full_frame_without_zoom_crop(self):
        with patch("media.branding.subprocess.run") as run:
            create_outro_video(8, 1920, 1080, 24, "20")
        command = run.call_args.args[0]
        video_filter = command[command.index("-vf") + 1]
        self.assertIn("setsar=1", video_filter)
        self.assertNotIn("zoompan", video_filter)
        self.assertNotIn("crop=", video_filter)

    def test_topic_bridge_renders_a_short_animated_topic_card(self):
        with tempfile.TemporaryDirectory() as directory:
            output_path = os.path.join(directory, "topic_bridge.mp4")
            frame_path = os.path.join(directory, "topic_bridge.png")
            font_stub = ImageFont.load_default()
            with patch("media_engine.get_system_font_path", return_value="/tmp/test-font.ttf"):
                with patch("PIL.ImageFont.truetype", return_value=font_stub):
                    with patch("media.branding.subprocess.run") as run:
                        result = create_topic_bridge_video(
                            "量子電腦對比特幣的真正威脅",
                            "先看問題，再拆解證據",
                            media_engine.get_system_font_path,
                            output_path=output_path,
                            frame_path=frame_path,
                            duration=4.5,
                        )
            self.assertEqual(result, output_path)
            self.assertTrue(os.path.isfile(frame_path))
            command = run.call_args.args[0]
            self.assertIn("zoompan", command[command.index("-vf") + 1])
            self.assertIn("fade=t=in", command[command.index("-vf") + 1])
            self.assertIn("topic_bridge.mp4", command[-1])

    def test_intro_theme_loops_under_topic_bridge_and_fades_at_combined_end(self):
        from media.branding import prepare_intro_audio

        with patch("media.branding.probe_media_duration", side_effect=[15.0, 19.5]):
            with patch("media.branding.subprocess.run") as run:
                prepare_intro_audio(
                    "info.mp3", "intro_cut.mp3",
                    target_duration=19.5, fade_duration=1.5, loop_source=True,
                )
        command = run.call_args.args[0]
        self.assertIn("-stream_loop", command)
        self.assertEqual(command[command.index("-stream_loop") + 1], "-1")
        audio_filter = command[command.index("-af") + 1]
        self.assertIn("afade=t=out:st=18.000:d=1.500", audio_filter)
        self.assertIn("apad=whole_dur=19.5", audio_filter)

    def test_short_audio_is_normalized_to_common_concat_format(self):
        from media.branding import normalize_short_audio_for_concat

        with patch("media.branding.subprocess.run") as run:
            result = normalize_short_audio_for_concat("input.mp4", "normalized.mp4")
        self.assertEqual(result, "normalized.mp4")
        command = run.call_args.args[0]
        self.assertIn("aresample=48000:async=1", command)
        self.assertIn("48000", command)
        self.assertIn("128k", command)
        self.assertIn("normalized.mp4", command)

    def test_short_outro_is_a_vertical_silent_common_asset(self):
        with tempfile.TemporaryDirectory() as directory:
            output_path = os.path.join(directory, "short_outro.mp4")
            frame_path = os.path.join(directory, "short_outro.png")
            with patch("media.branding.subprocess.run") as run:
                result = create_short_outro_video(
                    output_path=output_path,
                    frame_path=frame_path,
                    cat_avatar_path=os.path.join(directory, "missing-cat.png"),
                    dog_avatar_path=os.path.join(directory, "missing-dog.png"),
                    get_system_font_path=media_engine.get_system_font_path,
                    width=360,
                    height=640,
                    duration=3.0,
                    fps=30,
                )
            self.assertEqual(result, output_path)
            self.assertTrue(os.path.isfile(frame_path))
            command = run.call_args.args[0]
            self.assertIn("anullsrc=r=48000:cl=stereo", command)
            self.assertNotIn("outro.mp3", command)
            self.assertIn(output_path, command)
            self.assertIn("3.000", command)


    def test_brand_intro_inner_frame_clears_host_subtitle_in_all_main_pipelines(self):
        from pathlib import Path
        for path in ("build_minimal_story.py", "media/main_renderer.py", "build_special_topic.py", "media/tutorial_assets.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn('inner_frame={"rectangle": (606, 74, 1314, 620)', source, path)
            self.assertNotIn('inner_frame={"rectangle": (606, 74, 1314, 820)', source, path)


if __name__ == "__main__":
    unittest.main()
