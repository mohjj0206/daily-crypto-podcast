"""Regression tests for final-render visual QA diagnostics."""

import unittest
from unittest.mock import patch

from media.visual_qa import analyze_frame_samples, audit_rendered_scene_relevance


def _gray_frame(value, width=2, height=2):
    return bytes([value, value, value] * width * height)


class VisualQATests(unittest.TestCase):
    def _analyze(self, values, *, interval=3.0):
        frames = b"".join(_gray_frame(value) for value in values)
        return analyze_frame_samples(
            frames,
            width=2,
            height=2,
            black_mean_threshold=7,
            black_std_threshold=5,
            duplicate_difference_threshold=1,
            stall_ratio_threshold=0.85,
            sample_interval_seconds=interval,
        )

    def test_single_isolated_dark_sample_is_observation_not_publish_blocker(self):
        values = [10 + 2 * index for index in range(123)]
        values[61] = 0
        result = self._analyze(values)

        self.assertEqual(result["black_frame_count"], 1)
        self.assertEqual(result["status"], "ok")
        self.assertNotIn("dark_frames_detected", {item["code"] for item in result["warnings"]})
        self.assertIn("isolated_dark_frame", {item["code"] for item in result["observations"]})
        self.assertEqual(result["dark_frame_timestamps_seconds"], [183.0])

    def test_long_still_run_reports_exact_sample_interval(self):
        values = [20, 22, 24, 26, 40, 40, 40, 40, 42, 44]
        result = self._analyze(values, interval=3.0)

        self.assertEqual(result["longest_still_run_samples"], 3)
        self.assertEqual(result["longest_still_run_start_seconds"], 12.0)
        self.assertEqual(result["longest_still_run_end_seconds"], 21.0)

    def test_high_overall_similarity_is_observation_not_visual_defect(self):
        # Deliberate slow motion can produce many similar adjacent samples.
        # The overall ratio alone must not flag a scene; continuous-run
        # duration is evaluated separately by analyze_rendered_video.
        values = [40] * 20 + [42] + [40] * 20
        result = self._analyze(values, interval=1.0)

        self.assertIn(
            "high_near_duplicate_ratio",
            {item["code"] for item in result["observations"]},
        )
        self.assertNotIn(
            "visual_stall_suspected",
            {item["code"] for item in result["warnings"]},
        )
        self.assertEqual(result["status"], "ok")

    def test_consecutive_dark_samples_remain_a_blocking_warning(self):
        values = [20, 22, 0, 0, 24, 26]
        result = self._analyze(values)

        self.assertEqual(result["status"], "warning")
        self.assertIn("dark_frames_detected", {item["code"] for item in result["warnings"]})

    def test_rendered_scene_qa_samples_visual_panel_and_uses_two_of_three_frames(self):
        scores = iter([0.17, 0.22, 0.24])
        with patch("media.visual_qa.subprocess.run") as ffmpeg, patch(
            "media.broll_visual_relevance.score_image_relevance",
            side_effect=lambda _path, _query: {
                "available": True,
                "accepted": False,
                "score": next(scores),
                "query_phrases": ["elliptic curve cryptography"],
            },
        ):
            result = audit_rendered_scene_relevance(
                "story_main.mp4",
                [{
                    "segment": 4,
                    "source": "Pixabay",
                    "query": "elliptic curve cryptography",
                    "start_seconds": 100.0,
                    "end_seconds": 110.0,
                    "pixabay_seconds": 10.0,
                    "composition": "side_panel",
                }],
            )

        self.assertEqual(ffmpeg.call_count, 3)
        self.assertEqual(
            result["scenes"][0]["sample_timestamps_seconds"], [102.0, 105.0, 108.0]
        )
        self.assertEqual(result["scenes"][0]["status"], "accepted")
        self.assertEqual(result["scenes"][0]["relevance"]["matching_frames"], 2)
        filters = [
            call.args[0][call.args[0].index("-vf") + 1]
            for call in ffmpeg.call_args_list
        ]
        self.assertTrue(all("crop=iw*0.38:ih*0.78:iw*0.60" in value for value in filters))

    def test_rendered_scene_qa_still_rejects_weak_multi_frame_matches(self):
        scores = iter([0.22, 0.22, 0.10])
        with patch("media.visual_qa.subprocess.run"), patch(
            "media.broll_visual_relevance.score_image_relevance",
            side_effect=lambda _path, _query: {
                "available": True, "accepted": True, "score": next(scores),
            },
        ):
            result = audit_rendered_scene_relevance(
                "story_main.mp4",
                [{
                    "segment": 1, "source": "Pixabay",
                    "query": "bitcoin mining hardware",
                    "start_seconds": 0.0, "end_seconds": 10.0,
                    "pixabay_seconds": 10.0, "composition": "full_bleed",
                }],
            )

        self.assertEqual(result["scenes"][0]["status"], "rejected")
        self.assertLess(
            result["scenes"][0]["relevance"]["score"],
            result["scenes"][0]["relevance"]["threshold"],
        )


if __name__ == "__main__":
    unittest.main()
