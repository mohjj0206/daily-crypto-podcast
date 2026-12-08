import unittest

from media import broll_policy, visual_timeline


class VisualTimelineModuleTests(unittest.TestCase):
    def test_compatibility_facade_reexports_the_pure_timeline_functions(self):
        self.assertIs(
            broll_policy.normalize_visual_timeline,
            visual_timeline.normalize_visual_timeline,
        )
        self.assertIs(
            broll_policy.build_narration_visual_alignment,
            visual_timeline.build_narration_visual_alignment,
        )
        self.assertIs(
            broll_policy.analyze_subtitle_timeline,
            visual_timeline.analyze_subtitle_timeline,
        )

    def test_mini_story_playback_interval_remains_distinct_from_native_tail(self):
        rows = visual_timeline.normalize_visual_timeline([{
            "slide": 3,
            "start": 12.0,
            "duration": 8.0,
            "playback_seconds": 3.5,
            "source": "pixabay",
            "asset_ids": ["asset-1"],
        }])
        self.assertEqual(rows[0]["pixabay_seconds"], 3.5)
        self.assertEqual(rows[0]["native_fallback_seconds"], 4.5)
        self.assertEqual(rows[0]["start_seconds"], 12.0)

    def test_subtitle_coverage_is_calculated_inside_narration_window(self):
        result = visual_timeline.analyze_subtitle_timeline(
            [{"start": 9.0, "end": 11.0}, {"start": 11.0, "end": 14.0}],
            narration_start=10.0,
            narration_end=14.0,
        )
        self.assertEqual(result["coverage_ratio"], 1.0)
        self.assertEqual(result["warning_count"], 1)
        self.assertEqual(result["warnings"][0]["code"], "subtitle_before_narration")


if __name__ == "__main__":
    unittest.main()
