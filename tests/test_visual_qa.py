"""Regression tests for final-render visual QA diagnostics."""

import unittest

from media.visual_qa import analyze_frame_samples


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

    def test_consecutive_dark_samples_remain_a_blocking_warning(self):
        values = [20, 22, 0, 0, 24, 26]
        result = self._analyze(values)

        self.assertEqual(result["status"], "warning")
        self.assertIn("dark_frames_detected", {item["code"] for item in result["warnings"]})


if __name__ == "__main__":
    unittest.main()
