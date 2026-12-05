"""Regression tests for the shared narrated episode segment assembler."""

import os
import tempfile
import unittest

from media.episode_assembly import assemble_episode_segments


class EpisodeAssemblyTests(unittest.TestCase):
    def test_assembles_ordered_segments_with_optional_explicit_durations(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = [os.path.join(directory, name) for name in ("intro.mp4", "scene.mp4", "outro.mp4")]
            for path in paths:
                with open(path, "wb") as handle:
                    handle.write(b"segment")

            manifest = os.path.join(directory, "episode.concat.txt")
            output = os.path.join(directory, "episode.mp4")
            calls = []

            def fake_concat(manifest_path, output_path):
                calls.append((manifest_path, output_path))
                with open(output_path, "wb") as handle:
                    handle.write(b"assembled")

            result = assemble_episode_segments(
                [(paths[0], None), (paths[1], 2.5), (paths[2], 3.0)],
                manifest,
                output,
                label="test episode",
                concat=fake_concat,
            )

            self.assertEqual(result["segment_count"], 3)
            self.assertEqual(result["output_path"], output)
            self.assertEqual(calls, [(manifest, output)])
            with open(manifest, encoding="utf-8") as handle:
                content = handle.read()
            self.assertLess(content.index("intro.mp4"), content.index("scene.mp4"))
            self.assertLess(content.index("scene.mp4"), content.index("outro.mp4"))
            self.assertIn("duration 2.500000000", content)
            self.assertIn("duration 3.000000000", content)

    def test_rejects_missing_segments_before_running_ffmpeg(self):
        with tempfile.TemporaryDirectory() as directory:
            called = []
            with self.assertRaises(FileNotFoundError):
                assemble_episode_segments(
                    [(os.path.join(directory, "missing.mp4"), None)],
                    os.path.join(directory, "list.txt"),
                    os.path.join(directory, "out.mp4"),
                    concat=lambda *_: called.append(True),
                )
            self.assertEqual(called, [])

    def test_rejects_empty_sequences(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                assemble_episode_segments(
                    [], os.path.join(directory, "list.txt"),
                    os.path.join(directory, "out.mp4"),
                )


if __name__ == "__main__":
    unittest.main()
