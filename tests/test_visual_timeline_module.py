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

    def test_manual_visual_seconds_are_not_misclassified_as_native_fallback(self):
        rows = visual_timeline.normalize_visual_timeline([{
            "slide": 2,
            "start_seconds": 5.0,
            "duration_seconds": 20.0,
            "source": "manual_visual_asset",
            "pixabay_seconds": 0.0,
            "manual_visual_asset_seconds": 12.0,
            "manual_visual_asset_ids": ["user-selected-1", "user-selected-2"],
            "manual_visual_asset_count": 2,
            "native_fallback_seconds": 8.0,
        }])
        self.assertEqual(rows[0]["manual_visual_asset_seconds"], 12.0)
        self.assertEqual(rows[0]["manual_visual_asset_count"], 2)
        self.assertEqual(rows[0]["native_fallback_seconds"], 8.0)
        summary = visual_timeline.build_visual_timeline_summary(rows)
        self.assertEqual(summary["manual_visual_asset_seconds"], 12.0)

    def test_normalized_timeline_carries_source_asset_seconds(self):
        rows = visual_timeline.normalize_visual_timeline([{
            "slide": 1,
            "start_seconds": 0.0,
            "duration_seconds": 20.0,
            "source": "pixabay",
            "pixabay_seconds": 20.0,
            "asset_ids": ["a1", "a2"],
            "source_asset_seconds": [
                {"asset_id": "a1", "segment_seconds": 5.0, "asset_type": "video"},
                {"asset_id": "a2", "segment_seconds": 5.0, "asset_type": "image"},
            ],
        }])
        self.assertEqual(rows[0]["asset_ids"], ["a1", "a2"])
        self.assertEqual(rows[0]["source_asset_seconds"], [
            {"asset_id": "a1", "segment_seconds": 5.0, "asset_type": "video"},
            {"asset_id": "a2", "segment_seconds": 5.0, "asset_type": "image"},
        ])


if __name__ == "__main__":
    unittest.main()
