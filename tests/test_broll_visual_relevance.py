"""Tests for frame-based B-roll relevance scoring."""
import unittest
from unittest.mock import patch

from media import broll_visual_relevance as visual
import broll_engine


class BrollVisualRelevanceTests(unittest.TestCase):
    def test_query_phrases_are_split_and_deduplicated(self):
        phrases = visual._query_phrases("bitcoin   mining rigs, bitcoin mining facility")
        self.assertEqual(phrases[:2], ["bitcoin mining rigs", "bitcoin mining facility"])
        self.assertGreaterEqual(len(phrases), 2)
        self.assertLessEqual(len(phrases), 6)


    def test_video_frames_are_decoded_in_one_ffmpeg_process(self):
        import io
        from types import SimpleNamespace
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (672, 224), (20, 40, 60)).save(buffer, format="PNG")
        with patch.object(
            visual.subprocess, "run",
            return_value=SimpleNamespace(stdout=buffer.getvalue()),
        ) as run:
            frames = visual._sample_frames("sample.mp4", 10.0, count=3)
        self.assertEqual(len(frames), 3)
        self.assertEqual(frames[0].size, (224, 224))
        self.assertEqual(run.call_count, 1)
        command = run.call_args.args[0]
        self.assertEqual(command.count("-i"), 3)
        self.assertIn("hstack=inputs=3", " ".join(command))

    def test_missing_visual_model_fails_closed(self):
        with patch.object(visual, "_load_model", side_effect=ImportError("missing torch")):
            result = visual.score_video_relevance("not-a-real-file.mp4", "bitcoin mining")
        self.assertFalse(result["available"])
        self.assertFalse(result["accepted"])
        self.assertEqual(result["reason"], "visual_model_dependency_missing")

    def test_visual_thresholds_require_multiple_matching_frames(self):
        self.assertEqual(visual.MIN_MEAN_SIMILARITY, 0.205)
        self.assertEqual(visual.MIN_FRAME_SIMILARITY, 0.18)

    def test_audit_summary_reports_mean_selected_visual_similarity(self):
        events = [
            {
                "event": "pixabay_visual_screen",
                "visual_relevance": {"available": True, "accepted": True, "score": 0.26},
            },
            {
                "event": "pixabay_visual_screen",
                "visual_relevance": {"available": True, "accepted": False, "score": 0.15},
            },
            {
                "event": "selected",
                "visual_relevance": {"available": True, "accepted": True, "score": 0.26},
            },
        ]
        with patch.object(broll_engine, "_episode_audit", events):
            summary = broll_engine.get_episode_audit_summary()
        self.assertEqual(summary["visual_screens"], 2)
        self.assertEqual(summary["visual_accepted"], 1)
        self.assertEqual(summary["visual_rejected"], 1)
        self.assertEqual(summary["mean_visual_similarity"], 0.205)
        self.assertEqual(summary["mean_selected_visual_similarity"], 0.26)


if __name__ == "__main__":
    unittest.main()
