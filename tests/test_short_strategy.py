import unittest
from media.short_strategy import build_short_beats


class ShortStrategyTests(unittest.TestCase):
    def test_hook_conflict_context_cta_order(self):
        beats = build_short_beats("市場出現反常訊號", "資金流向與價格背離", "鏈上數據顯示交易所流入增加", "完整解析請看長片")
        self.assertEqual([item["role"] for item in beats], ["hook", "conflict", "context", "call_to_action"])

    def test_empty_and_duplicate_beats_are_removed(self):
        beats = build_short_beats("同一重點", "同一重點", "", "看完整影片")
        self.assertEqual([item["role"] for item in beats], ["hook", "call_to_action"])

    def test_timing_is_monotonic_and_bounded(self):
        beats = build_short_beats("A", "B", "C", "D", total_duration=8)
        delays = [item["delay_seconds"] for item in beats]
        self.assertEqual(delays, sorted(delays))
        self.assertLessEqual(delays[-1], 8 * 0.55)


if __name__ == "__main__":
    unittest.main()
