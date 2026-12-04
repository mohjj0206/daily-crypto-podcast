"""Tests for shared main/Shorts branding asset generation."""

import os
import tempfile
import unittest
from unittest.mock import patch

from media.branding import create_short_outro_video
import media_engine


class BrandingAssetTests(unittest.TestCase):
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
