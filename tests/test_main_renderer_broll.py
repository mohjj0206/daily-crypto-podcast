"""Regression tests for Daily's narration-aware B-roll query recovery."""
import unittest

from media.main_renderer import _resolve_daily_broll_query


class FakePresentation:
    def __init__(self, query):
        self.query = query
        self.payload = None

    def assign_broll_query(self, payload):
        self.payload = payload
        return self.query


class DailyBrollQueryTests(unittest.TestCase):
    def test_invalid_chinese_visual_query_falls_back_to_topic_aware_english_query(self):
        presentation = FakePresentation("ethereum staking, blockchain validator node")
        query = _resolve_daily_broll_query(
            {"visual_query": "以太坊質押驗證者節點"},
            "以太坊質押收入", "驗證者節點取得質押獎勵", "data", presentation,
        )
        self.assertIn("ethereum staking", query)
        self.assertIn("blockchain validator node", query)

    def test_valid_authored_query_is_preserved(self):
        presentation = FakePresentation("fallback query")
        query = _resolve_daily_broll_query(
            {"visual_query": "bitcoin mining rigs, industrial server facility"},
            "比特幣挖礦", "礦場算力變化", "evidence", presentation,
        )
        self.assertIn("bitcoin mining rigs", query)
        self.assertNotIn("fallback query", query)

    def test_full_spoken_dialogue_is_used_to_rebuild_missing_query(self):
        presentation = FakePresentation("quantum computing laboratory, cybersecurity research")
        _resolve_daily_broll_query(
            {"visual_query": "無效中文查詢", "dialogue": [{"role": "女", "text": "量子電腦可能影響密碼學"}]},
            "量子風險", "密碼學安全", "evidence", presentation,
        )
        self.assertIn("量子電腦", presentation.payload["body"])


if __name__ == "__main__":
    unittest.main()
