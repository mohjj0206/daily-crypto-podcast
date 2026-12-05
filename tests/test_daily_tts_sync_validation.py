import unittest

from media.subtitles import validate_caption_timeline


class DailyTtsSyncValidationTests(unittest.TestCase):
    def test_accepts_contiguous_caption_events_covering_actual_audio(self):
        result = validate_caption_timeline([
            {"start_seconds": 15.0, "end_seconds": 15.8, "text": "第一句"},
            {"start_seconds": 15.8, "end_seconds": 16.4, "text": "第二句"},
        ], 15.0, 16.4)
        self.assertEqual(result["event_count"], 2)
        self.assertAlmostEqual(result["covered_seconds"], 1.4)

    def test_rejects_missing_caption_events(self):
        with self.assertRaisesRegex(RuntimeError, "沒有產生任何字幕事件"):
            validate_caption_timeline([], 0.0, 1.0)

    def test_rejects_caption_gap(self):
        with self.assertRaisesRegex(RuntimeError, "缺口"):
            validate_caption_timeline([
                {"start_seconds": 0.0, "end_seconds": 0.4, "text": "第一句"},
                {"start_seconds": 0.5, "end_seconds": 1.0, "text": "第二句"},
            ], 0.0, 1.0)

    def test_rejects_caption_overlap(self):
        with self.assertRaisesRegex(RuntimeError, "重疊"):
            validate_caption_timeline([
                {"start_seconds": 0.0, "end_seconds": 0.6, "text": "第一句"},
                {"start_seconds": 0.5, "end_seconds": 1.0, "text": "第二句"},
            ], 0.0, 1.0)

    def test_rejects_blank_caption_even_if_time_is_covered(self):
        with self.assertRaisesRegex(RuntimeError, "文字無效"):
            validate_caption_timeline([
                {"start_seconds": 0.0, "end_seconds": 1.0, "text": "  "},
            ], 0.0, 1.0)

    def test_rejects_caption_end_before_audio_end(self):
        with self.assertRaisesRegex(RuntimeError, "終點未覆蓋"):
            validate_caption_timeline([
                {"start_seconds": 0.0, "end_seconds": 0.8, "text": "未講完"},
            ], 0.0, 1.0)


if __name__ == "__main__":
    unittest.main()
