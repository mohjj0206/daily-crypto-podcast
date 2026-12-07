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
        presentation = FakePresentation("bitcoin mining rigs")
        query = _resolve_daily_broll_query(
            {"visual_query": "以太坊質押驗證者節點"},
            "以太坊質押收入", "驗證者節點取得質押獎勵", "data", presentation,
        )
        self.assertIn("bitcoin mining rigs", query)
        self.assertNotIn("質押", query)

    def test_valid_authored_query_is_preserved(self):
        presentation = FakePresentation("fallback query")
        query = _resolve_daily_broll_query(
            {"visual_query": "bitcoin mining rigs, industrial server facility"},
            "比特幣挖礦", "礦場算力變化", "evidence", presentation,
        )
        self.assertIn("bitcoin mining rigs", query)
        self.assertNotIn("fallback query", query)

    def test_authored_mining_query_is_rejected_for_leveraged_loan_title(self):
        presentation = FakePresentation(
            "bitcoin backed loan, institutional crypto lending, digital asset collateral"
        )
        query = _resolve_daily_broll_query(
            {"visual_query": "bitcoin mining rigs, industrial server facility"},
            "比特幣槓桿清算與抵押借款",
            "機構貸款需要補繳抵押品，否則可能觸發清算。",
            "evidence",
            presentation,
        )
        self.assertIn("loan", query)
        self.assertNotIn("mining", query)

    def test_institutional_scene_gets_specific_investor_footage_query(self):
        from presentation import assign_broll_query
        query = assign_broll_query({
            "title": "提到機構",
            "body": "機構資金正在觀望，投資人評估風險。",
        })
        self.assertIn("institutional investors", query)
        self.assertNotIn("financial market chart", query)

    def test_generic_authored_query_is_replaced_by_specific_scene_context(self):
        presentation = FakePresentation(
            "crypto market sentiment analytics, fear and greed index trading screen, cryptocurrency trader reaction"
        )
        query = _resolve_daily_broll_query(
            {"visual_query": "financial market chart, trading desk monitors, stock market ticker, trader computer monitors"},
            "恐慌指數掉到 8：市場真的在怕什麼？",
            "市場情緒與投資人避險行為出現變化。",
            "evidence",
            presentation,
        )
        self.assertIn("sentiment", query)
        self.assertNotIn("financial market chart", query)

    def test_full_spoken_dialogue_is_used_to_rebuild_missing_query(self):
        presentation = FakePresentation("quantum computing laboratory, cybersecurity research")
        _resolve_daily_broll_query(
            {"visual_query": "無效中文查詢", "dialogue": [{"role": "女", "text": "量子電腦可能影響密碼學"}]},
            "量子風險", "密碼學安全", "evidence", presentation,
        )
        self.assertIn("量子電腦", presentation.payload["body"])


if __name__ == "__main__":
    unittest.main()
