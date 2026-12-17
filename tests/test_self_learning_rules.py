"""自我學習落地檢查（2026-12-17）：學結構不學誇大，排除直播型。"""
import unittest

from scripts.narration_rules import (
    check_comment_question,
    check_counterpoint,
    check_invalidation_condition,
    check_opening_evidence_structure,
    check_title_no_hype,
)


class TestSelfLearningRules(unittest.TestCase):
    def test_hype_title_blocked(self):
        self.assertFalse(check_title_no_hype("比特幣歸零？一切都結束了")["ok"])
        self.assertFalse(check_title_no_hype("大跌反而是入市機會，抄底訊號")["ok"])
        self.assertTrue(check_title_no_hype("五天跌25%，比特幣還安全嗎？")["ok"])
        self.assertTrue(check_title_no_hype("43,000是底，還是慢熊中途？")["ok"])

    def test_opening_structure(self):
        good = ("比特幣五天跌25%，是2022年以來最慘的一週。"
                "這是底部還是還沒跌完？看三個數字：ETF流向、清算、交易所儲備。")
        self.assertTrue(check_opening_evidence_structure(good)["ok"])
        self.assertFalse(check_opening_evidence_structure("今天市場很熱鬧。")["ok"])

    def test_invalidation_and_counterpoint(self):
        text = "不過另一派認為這只是槓桿清算。如果出現ETF連續流入，我會改變看法。"
        self.assertTrue(check_invalidation_condition(text)["ok"])
        self.assertTrue(check_counterpoint(text)["ok"])
        self.assertFalse(check_invalidation_condition("價格跌了。")["ok"])

    def test_comment_question(self):
        self.assertTrue(check_comment_question(
            "你覺得這次比較像技術風險，還是槓桿清算？")["ok"])
        self.assertFalse(check_comment_question("你買了嗎？要抄底嗎？")["ok"])
        self.assertFalse(check_comment_question("看這裡 https://example.com")["ok"])


if __name__ == "__main__":
    unittest.main()
