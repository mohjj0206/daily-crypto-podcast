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
        self.assertGreater(result["cat"][0]["start"], 0.3)
        self.assertGreater(result["cat"][1]["start"], 9.0)

    def test_quantum_and_major_security_risks_trigger_serious_host_attention(self):
        events = [{
            "start_seconds": 0.0,
            "end_seconds": 3.0,
            "text": "量子威脅值得認真處理，但這不代表比特幣已經遭到破解。",
        }]
        speakers = {"F": [(0.0, 3.0)], "M": [(0.0, 3.0)]}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(result["cat"][0]["triggers"], ["critical_risk"])
        self.assertEqual(result["dog"][0]["triggers"], ["critical_risk"])

    def test_reaction_begins_near_the_trigger_phrase_not_sentence_start(self):
        events = [{
            "start_seconds": 0.0,
            "end_seconds": 10.0,
            "text": "先交代市場背景，接著突然暴跌",
        }]
        speakers = {"F": [(0.0, 10.0)], "M": []}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(len(result["cat"]), 1)
        self.assertGreater(result["cat"][0]["start"], 5.0)
        self.assertLess(result["cat"][0]["start"], 9.5)

    def test_genuine_surprise_phrases_trigger_a_host_reaction(self):
        events = [{"start": 0.0, "end": 2.0, "text": "這個結果真的令人驚訝"}]
        result = build_reaction_intervals(events, {"F": [(0.0, 2.0)], "M": []})
        self.assertEqual(len(result["cat"]), 1)
        self.assertEqual(result["cat"][0]["triggers"], ["unexpected_data"])

    def test_negated_or_unrelated_mentions_do_not_trigger(self):
        events = [
            {"start": 0, "end": 1, "text": "目前並未出現暴跌"},
            {"start": 1, "end": 2, "text": "稍後再觀察是否突破新高"},
            {"start": 2, "end": 3, "text": "這個判斷尚未獲得驗證"},
            {"start": 3, "end": 4, "text": "如果策略奏效，市場可能反彈"},
            {"start": 4, "end": 5, "text": "這次走勢不如預期"},
            {"start": 5, "end": 6, "text": "希望策略奏效，但還沒有數據證實"},
        ]
        speakers = {"F": [(0, 6)], "M": []}
        result = build_reaction_intervals(events, speakers)
        # Phrase detection is intentionally conservative for explicit negation and hypotheticals.
        self.assertEqual(result["cat"], [])
        self.assertEqual(result["cat_nod_smug"], [])

    def test_reaction_report_records_assets_and_exact_trigger_timing(self):
        import json
        import os
        import tempfile
        from unittest.mock import patch
        from media.emotional_reactions import write_reaction_report

        intervals = {
            "cat": [{"start": 1.0, "end": 3.0, "text": "BTC 暴跌", "triggers": ["market_drop"]}],
            "dog": [],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "host_reactions.json")
            with patch("media.emotional_reactions.os.path.isfile", side_effect=lambda name: name == "cat_shocked_react.mp4"):
                report = write_reaction_report(path, "daily_main", intervals)
            with open(path, encoding="utf-8") as handle:
                saved = json.load(handle)
        self.assertEqual(report["reaction_count"], 1)
        self.assertTrue(saved["asset_availability"]["cat_shocked_react.mp4"])
        self.assertFalse(saved["asset_availability"]["dog_shocked_react.mp4"])
        self.assertEqual(saved["reactions"]["cat"][0]["start"], 1.0)

    def test_no_reaction_is_returned_when_speaker_timing_does_not_overlap(self):
        events = [{"start": 4, "end": 5, "text": "市場出現驚人數據"}]
        speakers = {"F": [(0, 3)], "M": [(5, 7)]}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(result, {"cat": [], "dog": [], "cat_nod_smug": [], "cat_laugh": []})

    def test_cat_nod_smug_appears_for_validated_insight_even_when_dog_is_speaking(self):
        events = [
            {"start_seconds": 0.0, "end_seconds": 3.0, "text": "先前的判斷，果然獲得數據驗證"},
        ]
        speakers = {"F": [], "M": [(0.0, 3.0)]}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(len(result["cat_nod_smug"]), 1)
        self.assertEqual(result["cat_nod_smug"][0]["triggers"], ["cat_nod_smug"])
        self.assertEqual(result["cat"], [])
        self.assertEqual(result["dog"], [])
        self.assertGreaterEqual(result["cat_nod_smug"][0]["start"], 1.0)
        self.assertLessEqual(result["cat_nod_smug"][0]["end"], 3.0)

    def test_cat_nod_smug_is_limited_by_cooldown(self):
        events = [
            {"start": 0.0, "end": 2.0, "text": "果然符合我們先前的預期"},
            {"start": 4.0, "end": 6.0, "text": "這個推論再次獲得驗證"},
            {"start": 16.0, "end": 18.0, "text": "數據證實了我們的判斷"},
        ]
        speakers = {"F": [(0.0, 18.0)], "M": []}
        result = build_reaction_intervals(events, speakers)
        self.assertEqual(len(result["cat_nod_smug"]), 2)

    def test_reaction_report_includes_the_new_cat_asset(self):
        import json
        import os
        import tempfile
        from unittest.mock import patch
        from media.emotional_reactions import write_reaction_report

        intervals = {
            "cat": [],
            "dog": [],
            "cat_nod_smug": [{
                "start": 2.0, "end": 4.8, "text": "果然符合預期",
                "triggers": ["cat_nod_smug"],
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "host_reactions.json")
            with patch(
                "media.emotional_reactions.os.path.isfile",
                side_effect=lambda name: name == "cat_think_nod_smug_ez.mp4",
            ):
                report = write_reaction_report(path, "daily_main", intervals)
            with open(path, encoding="utf-8") as handle:
                saved = json.load(handle)
        self.assertEqual(report["reaction_count"], 1)
        self.assertTrue(saved["asset_availability"]["cat_think_nod_smug_ez.mp4"])
        self.assertEqual(saved["reactions"]["cat_nod_smug"][0]["start"], 2.0)


if __name__ == "__main__":
    unittest.main()
