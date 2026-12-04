import unittest
from scripts.youtube_analytics import build_audience_insights, normalize_ctr, parse_iso_duration


class YouTubeAnalyticsTests(unittest.TestCase):
    def test_parse_iso_duration(self):
        self.assertEqual(parse_iso_duration("PT1H2M3S"), 3723)
        self.assertEqual(parse_iso_duration("PT45S"), 45)
        self.assertEqual(parse_iso_duration("invalid"), 0)

    def test_ctr_normalization(self):
        self.assertEqual(normalize_ctr(0.042), 4.2)
        self.assertEqual(normalize_ctr(4.2), 4.2)
        self.assertIsNone(normalize_ctr(None))

    def test_compare_same_format_and_create_signals(self):
        rows = [
            {"video_id": "long-1", "format": "long", "impressions": 2000, "ctr_percent": 2.0, "average_view_percentage": 18},
            {"video_id": "long-2", "format": "long", "impressions": 2500, "ctr_percent": 6.0, "average_view_percentage": 42},
            {"video_id": "short-1", "format": "short", "impressions": 50, "ctr_percent": 1.0, "average_view_percentage": 30},
        ]
        result = build_audience_insights(rows)
        self.assertIn("long", result["format_benchmarks"])
        self.assertIn("short", result["format_benchmarks"])
        signals = {item["signal"] for item in result["recommendations"]}
        self.assertIn("low_ctr", signals)
        self.assertIn("low_retention", signals)

    def test_shorts_are_not_scored_by_thumbnail_ctr(self):
        result = build_audience_insights([
            {"video_id": "s1", "format": "short", "impressions": 10000, "ctr_percent": 0.1, "average_view_percentage": 40},
            {"video_id": "s2", "format": "short", "impressions": 10000, "ctr_percent": 8.0, "average_view_percentage": 40},
        ])
        self.assertIsNone(result["format_benchmarks"]["short"]["median_ctr_percent"])
        self.assertFalse(any(item["signal"] == "low_ctr" for item in result["recommendations"]))

    def test_low_impressions_do_not_trigger_ctr_alarm(self):
        result = build_audience_insights([
            {"video_id": "a", "format": "long", "impressions": 10, "ctr_percent": 0.1, "average_view_percentage": 30},
            {"video_id": "b", "format": "long", "impressions": 1000, "ctr_percent": 6.0, "average_view_percentage": 30},
        ])
        self.assertFalse(any(item["signal"] == "low_ctr" for item in result["recommendations"]))


if __name__ == "__main__":
    unittest.main()
