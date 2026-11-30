"""Regression tests for subtitle-triggered mascot reaction timing."""

import unittest

from media.emotional_reactions import build_reaction_intervals


class ContextualReactionTimelineTests(unittest.TestCase):
    def test_market_turning_points_trigger_the_current_speaker_only(self):
        events = [
            {"start_seconds": 0.2, "end_seconds": 1.2, "text": "比特幣突破歷史新高"},
            {"start_seconds": 3.0, "end_seconds": 4.0, "text": "市場突然暴跌"},
        ]
        speakers = {"F": [(0.0, 2.5)], "M": [(2.8, 4.2)]}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(len(result["cat"]), 1)
        self.assertEqual(len(result["dog"]), 1)
        self.assertEqual(result["cat"][0]["triggers"], ["breakout_or_surge"])
        self.assertEqual(result["dog"][0]["triggers"], ["market_drop"])
        self.assertLessEqual(result["cat"][0]["end"], 2.5)
        self.assertLessEqual(result["dog"][0]["end"], 4.2)

    def test_surprising_statistics_trigger_reaction_but_normal_copy_does_not(self):
        events = [
            (0.0, 1.0, "今天先看市場背景與基本面"),
            (1.0, 2.0, "這是一組驚人的鏈上數據"),
            (3.0, 4.0, "資產配置仍須注意風險"),
        ]
        speakers = {"F": [(0.0, 4.0)], "M": []}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(len(result["cat"]), 1)
        self.assertEqual(result["cat"][0]["triggers"], ["unexpected_data"])
        self.assertGreaterEqual(result["cat"][0]["start"], 1.0)

    def test_cooldown_prevents_reaction_on_every_adjacent_keyword(self):
        events = [
            {"start": 0.0, "end": 0.8, "text": "BTC 暴跌"},
            {"start": 1.0, "end": 1.8, "text": "ETH 暴跌"},
            {"start": 9.0, "end": 9.8, "text": "SOL 突破新高"},
        ]
        speakers = {"F": [(0.0, 10.0)], "M": []}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(len(result["cat"]), 2)
        self.assertEqual(result["cat"][0]["start"], 0.0)
        self.assertEqual(result["cat"][1]["start"], 9.0)

    def test_negated_or_unrelated_mentions_do_not_trigger(self):
        events = [
            {"start": 0, "end": 1, "text": "目前並未出現暴跌"},
            {"start": 1, "end": 2, "text": "稍後再觀察是否突破新高"},
        ]
        speakers = {"F": [(0, 2)], "M": []}
        result = build_reaction_intervals(events, speakers)
        # Phrase detection is intentionally conservative for explicit negation and hypotheticals.
        self.assertEqual(result["cat"], [])

    def test_no_reaction_is_returned_when_speaker_timing_does_not_overlap(self):
        events = [{"start": 4, "end": 5, "text": "市場出現驚人數據"}]
        speakers = {"F": [(0, 3)], "M": [(5, 7)]}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(result, {"cat": [], "dog": []})


if __name__ == "__main__":
    unittest.main()
