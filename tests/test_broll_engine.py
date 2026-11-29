"""Regression tests for Pixabay B-roll helpers."""

import os
import tempfile
import unittest

import broll_engine


class BrollConcatListTests(unittest.TestCase):
    def test_concat_list_uses_real_newlines_between_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            list_path = os.path.join(directory, "concat.txt")
            paths = [
                os.path.join(directory, "clip_a.mp4"),
                os.path.join(directory, "motion_fallback.mp4"),
            ]

            broll_engine._write_concat_list(list_path, paths)

            with open(list_path, "r", encoding="utf-8") as handle:
                lines = handle.read().splitlines()

        self.assertEqual(lines, [f"file '{path}'" for path in paths])
        self.assertEqual(len(lines), 2)
        self.assertNotIn(r"\n", lines[0])


if __name__ == "__main__":
    unittest.main()
