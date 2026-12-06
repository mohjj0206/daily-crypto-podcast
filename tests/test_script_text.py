"""Regression tests for shared script text helpers."""

import unittest

from scripts.editorial import _clean_dynamic_title
from scripts.text import (
    clean_slide_text,
    clean_slide_title,
    clean_txt,
    normalize_long_term_terms,
    present_metric,
    silence_gap_leaks,
    split_news_summary,
)


class ScriptTextTests(unittest.TestCase):
    def test_metric_cleanup_drops_only_incomplete_sentences(self):
        self.assertEqual(
            present_metric("BTC 上漲 3%。MVRV 資料缺失，請略過。ETH 上漲 2%。"),
            "BTC 上漲 3%。ETH 上漲 2%。",
        )

    def test_gap_leaks_are_removed_without_dropping_valid_lines(self):
        result = silence_gap_leaks("男：BTC 價格回升。\n女：API 異常，請略過。\n男：市場仍有風險。")
        self.assertIn("BTC 價格回升", result)
        self.assertIn("市場仍有風險", result)
        self.assertNotIn("API 異常", result)

    def test_slide_title_normalization(self):
        self.assertEqual(clean_slide_title("1. 市場焦點一｜BTC 長期趨勢"), "BTC 長期趨勢")
        self.assertEqual(clean_slide_title("BTC ‘量子威脅’ 與 ‘抗量子升級’"), "BTC 量子威脅 與 抗量子升級")
        self.assertEqual(clean_slide_text("BTC（發布時間：2026-11-29）"), "BTC")

    def test_slide_control_number_artifacts_are_removed_without_losing_real_numbers(self):
        cleaned = clean_slide_text("[SLIDE_12]\n第 3 頁\nBTC 價格 $87,500，RSI 42。\nPage 4")
        self.assertEqual(cleaned, "BTC 價格 $87,500，RSI 42。")
        self.assertEqual(clean_slide_text("1. BTC 價格回升\n2) ETH 仍落後"), "BTC 價格回升\nETH 仍落後")

    def test_fragmentary_editorial_headlines_fall_back_to_complete_topic_titles(self):
        self.assertEqual(
            _clean_dynamic_title("這個事件可能帶來的", "比特幣資金流向出現反轉"),
            "比特幣資金流向出現反轉",
        )
        self.assertEqual(
            _clean_dynamic_title("BTC 資金流向轉弱", "備用標題"),
            "BTC 資金流向轉弱",
        )

    def test_long_term_terms_and_news_summary(self):
        self.assertEqual(normalize_long_term_terms("HODLers 與位元汪"), "長期持有者 與比特汪")
        positive, risk = split_news_summary("利多：ETF 資金流入；風險：市場波動")
        self.assertEqual(positive, "ETF 資金流入")
        self.assertEqual(risk, "市場波動")

    def test_source_boilerplate_is_removed(self):
        self.assertEqual(clean_txt("BTC 報導。延伸閱讀：更多內容"), "BTC 報導。")


if __name__ == "__main__":
    unittest.main()
