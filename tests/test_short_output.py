import os
import tempfile
import unittest
from unittest.mock import patch

from media.short_output import finalize_short_output


class _Core:
    def __init__(self):
        self.calls = []

    def validate_output(self, path, label, **kwargs):
        self.calls.append((path, label, kwargs))
        return kwargs["expected_duration"]


class SharedShortFinalizerTests(unittest.TestCase):
    def test_finalizer_checks_narration_and_final_portrait_output(self):
        with tempfile.TemporaryDirectory() as directory:
            narration = os.path.join(directory, "narration.mp4")
            normalized = os.path.join(directory, "normalized.mp4")
            outro = os.path.join(directory, "outro.mp4")
            manifest = os.path.join(directory, "concat.txt")
            combined = os.path.join(directory, "combined.mp4")
            output = os.path.join(directory, "output.mp4")
            for path in (narration, outro):
                with open(path, "wb") as handle:
                    handle.write(b"fixture")
            core = _Core()

            def normalize(_source, target):
                with open(target, "wb") as handle:
                    handle.write(b"normalized")

            def create_outro(**_kwargs):
                return outro

            def write_manifest(entries, path):
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(str(entries))

            def concat(_manifest, target):
                with open(target, "wb") as handle:
                    handle.write(b"final")

            with patch("media.short_output.normalize_short_audio_for_concat", side_effect=normalize), \
                 patch("media.short_output.create_short_outro_video", side_effect=create_outro), \
                 patch("media.short_output.write_concat_manifest", side_effect=write_manifest), \
                 patch("media.short_output.concat_media", side_effect=concat), \
                 patch("media.audio.master_final_video_audio",
                       return_value={"status": "ok", "subtitle_track": False,
                                     "outro_bed_tail_dbfs": None}):
                result = finalize_short_output(
                    core,
                    narration_video_path=narration,
                    output_path=output,
                    normalized_path=normalized,
                    outro_path=outro,
                    concat_manifest_path=manifest,
                    combined_path=combined,
                    narration_duration=42.0,
                    label="Test Shorts",
                    get_system_font_path=lambda: "font.ttf",
                    width=1080,
                    height=1920,
                    fps=30,
                    crf="20",
                )

            self.assertEqual(len(core.calls), 2)
            self.assertEqual(core.calls[0][2]["expected_duration"], 42.0)
            self.assertEqual(core.calls[1][2]["expected_duration"], 45.0)
            self.assertEqual(core.calls[1][2]["expected_dimensions"], (1080, 1920))
            self.assertEqual(result["verified_duration"], 45.0)
            self.assertTrue(os.path.isfile(output))


if __name__ == "__main__":
    unittest.main()
