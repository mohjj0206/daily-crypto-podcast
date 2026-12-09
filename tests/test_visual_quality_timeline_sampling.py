"""Tests for slide-aware frame sampling in Visual Quality 2.0."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.visual_quality_2 import _timeline_review_samples


class TimelineReviewSamplingTests(unittest.TestCase):
    def test_samples_each_slide_after_last_text_reveal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story_visual_timeline.json"
            path.write_text(json.dumps([
                {
                    "page": 1, "start_seconds": 10, "duration_seconds": 30,
                    "insight_reveal_seconds": [2, 8, 18],
                },
                {
                    "page": 2, "start_seconds": 40, "duration_seconds": 20,
                    "insight_reveal_seconds": [3, 7],
                },
            ]), encoding="utf-8")
            samples = _timeline_review_samples(path, 90)
        self.assertEqual([item["page"] for item in samples], [1, 2])
        self.assertEqual(samples[0]["timestamp_seconds"], 28.45)
        self.assertEqual(samples[1]["timestamp_seconds"], 47.45)
        self.assertTrue(all(item["kind"] == "slide_after_final_reveal" for item in samples))

    def test_caps_samples_without_losing_deck_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story_visual_timeline.json"
            path.write_text(json.dumps([
                {
                    "page": index + 1, "start_seconds": index * 10,
                    "duration_seconds": 9,
                    "insight_reveal_seconds": [2, 5],
                }
                for index in range(40)
            ]), encoding="utf-8")
            samples = _timeline_review_samples(path, 400, max_samples=12)
        self.assertEqual(len(samples), 12)
        self.assertEqual(samples[0]["page"], 1)
        self.assertEqual(samples[-1]["page"], 40)


if __name__ == "__main__":
    unittest.main()
