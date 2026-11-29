"""Tests for frame-based B-roll relevance scoring."""
import unittest
from unittest.mock import patch

from media import broll_visual_relevance as visual


class BrollVisualRelevanceTests(unittest.TestCase):
    def test_query_phrases_are_split_and_deduplicated(self):
        self.assertEqual(
            visual._query_phrases("bitcoin mining rigs, bitcoin mining facility"),
            ["bitcoin mining rigs", "bitcoin mining facility"],
        )

    def test_missing_visual_model_fails_closed(self):
        with patch.object(visual, "_load_model", side_effect=ImportError("missing torch")):
            result = visual.score_video_relevance("not-a-real-file.mp4", "bitcoin mining")
        self.assertFalse(result["available"])
        self.assertFalse(result["accepted"])
        self.assertEqual(result["reason"], "visual_model_dependency_missing")

    def test_visual_thresholds_require_multiple_matching_frames(self):
        self.assertEqual(visual.MIN_MEAN_SIMILARITY, 0.22)
        self.assertEqual(visual.MIN_FRAME_SIMILARITY, 0.20)


if __name__ == "__main__":
    unittest.main()
