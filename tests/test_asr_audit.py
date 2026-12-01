import unittest
from media.asr_audit import _expected_text_for_window, _plain_text, _sample_windows


class FinalAudioASRTests(unittest.TestCase):
    def test_windows_are_distributed_and_non_overlapping(self):
        windows = _sample_windows(10, 130, count=3, window_seconds=18)
        self.assertEqual(len(windows), 3)
        for previous, current in zip(windows, windows[1:]):
            self.assertGreaterEqual(current[0], previous[0] + previous[1])

    def test_narration_windows_select_whole_short_tts_chunks(self):
        from media.asr_audit import _narration_sample_windows
        rows = [
            {"start_seconds": 0, "end_seconds": 6, "text": "第一句"},
            {"start_seconds": 6, "end_seconds": 12, "text": "第二句"},
            {"start_seconds": 12, "end_seconds": 40, "text": "第三句"},
            {"start_seconds": 40, "end_seconds": 46, "text": "第四句"},
        ]
        self.assertEqual(_narration_sample_windows(rows, count=3),
                         [(0.0, 6.0), (12.0, 28.0), (40.0, 6.0)])

    def test_short_range_uses_one_window(self):
        self.assertEqual(_sample_windows(2, 8, count=3, window_seconds=18), [(2.0, 6.0)])

    def test_invalid_range_returns_no_windows(self):
        self.assertEqual(_sample_windows(5, 5), [])
        self.assertEqual(_sample_windows("bad", 10), [])

    def test_text_normalization(self):
        self.assertEqual(_plain_text(" BTC 價格：$68,000！ "), "btc價格68000")

    def test_expected_text_uses_overlapping_narration(self):
        rows = [
            {"start_seconds": 0, "end_seconds": 4, "text": "第一段"},
            {"start_seconds": 5, "end_seconds": 9, "text": "第二段"},
            {"start_seconds": 10, "end_seconds": 14, "text": "第三段"},
        ]
        self.assertEqual(_expected_text_for_window(rows, 4, 10), "第二段")


if __name__ == "__main__":
    unittest.main()
