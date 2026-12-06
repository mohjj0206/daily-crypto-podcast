"""Tests for shared main/Shorts branding asset generation."""

import os
import tempfile
import unittest
from unittest.mock import patch

from media.branding import (
    build_intro_animation_filter,
    create_short_outro_video,
    create_topic_bridge_video,
)
import media_engine


class BrandingAssetTests(unittest.TestCase):
    def test_intro_animation_preserves_aspect_ratio_and_fits_safe_area(self):
        graph, geometry = build_intro_animation_filter(1920, 1080, 15, 24, 120)
        self.assertEqual(geometry, {"box": 652, "x": 634, "y": 96})
        self.assertIn("force_original_aspect_ratio=decrease", graph)
        self.assertIn("pad=652:652:(ow-iw)/2:(oh-ih)/2", graph)
        self.assertNotIn("crop=", graph)
        self.assertIn("overlay=634:96", graph)

    def test_intro_animation_fits_small_canvas_without_overflow(self):
        graph, geometry = build_intro_animation_filter(1280, 720, 12, 30, 90)
        self.assertLessEqual(geometry["x"] + geometry["box"], 1280)
        self.assertLessEqual(geometry["y"] + geometry["box"], 720)

    def test_topic_bridge_renders_a_short_animated_topic_card(self):
        with tempfile.TemporaryDirectory() as directory:
            output_path = os.path.join(directory, "topic_bridge.mp4")
            frame_path = os.path.join(directory, "topic_bridge.png")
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


if __name__ == "__main__":
    unittest.main()
