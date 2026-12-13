"""Regression tests for editorial brief parsing and validation."""

import json
import unittest

from scripts.brief import (
    _ensure_slide_anchors,
    _pad_slide_news,
    _pad_slide_week,
    _parse_editorial_brief,
    _spoken_chars,
    _slide_narration_metrics,
)


class EditorialBriefTests(unittest.TestCase):
    def test_slide_anchors_require_exact_order(self):
        script = "[SLIDE_1] 開場\n[SLIDE_2] 數據"
        self.assertEqual(_ensure_slide_anchors(script, 2), script)
        with self.assertRaises(RuntimeError):
            _ensure_slide_anchors("[SLIDE_2] 數據\n[SLIDE_1] 開場", 2)

    def test_news_cards_are_not_fabricated_to_fill_slots(self):
        cards = _pad_slide_news(
            [{"source_news_number": 1, "slide_title": "BTC ETF", "positive": "資金流入"}],
            {"entries": [{"title": "其他新聞", "summary": "摘要"}]},
        )
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["slide_title"], "BTC ETF")

    def test_news_cards_without_a_valid_source_are_rejected(self):
        cards = _pad_slide_news(
            [
                {"source_news_number": 99, "slide_title": "虛構新聞", "positive": "沒有來源"},
                {"source_news_number": 1, "slide_title": "BTC ETF", "positive": "資金流入"},
            ],
            {"entries": [{"title": "Bitcoin ETF 資金流入", "summary": "有來源的新聞摘要"}]},
        )
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["source_news_number"], 1)
        self.assertEqual(cards[0]["source_title"], "Bitcoin ETF 資金流入")

    def test_week_conditions_are_filtered_and_limited(self):
        self.assertEqual(
            _pad_slide_week(["條件一", "", "條件二", "條件三", "條件四"], {}),
            ["條件一", "條件二", "條件三"],
        )

    def test_editorial_brief_parses_json_and_keeps_supported_fields(self):
        payload = {
            "title": "BTC ETF 資金變化",
            "editorial_lead": "BTC ETF 資金變化值得追蹤",
            "slide_news": [{"source_news_number": 1, "slide_title": "ETF", "positive": "資金流入"}],
            "slide_week": ["價格站回均線"],
            "slide_titles": ["市場焦點"],
            "slide_plan": [{"title": "市場焦點"}],
        }
        brief = _parse_editorial_brief(
            json.dumps(payload),
            mdata={"entries": [{"title": "Bitcoin ETF 資金流入", "summary": "資金流入摘要"}]},
        )
        self.assertEqual(brief["title"], payload["title"])
        self.assertEqual(len(brief["slide_news"]), 1)
        self.assertEqual(brief["slide_week"], ["價格站回均線"])
        self.assertEqual(brief["slide_plan"], payload["slide_plan"])

    def test_missing_editorial_lead_uses_today_market_data_not_generic_copy(self):
        brief = _parse_editorial_brief(
            json.dumps({"title": "", "editorial_lead": ""}),
            mdata={
                "btc_pct": -3.0,
                "eth_pct": 0.5,
                "fng_num": 20,
                "cur_p": "60000",
                "ma200d": "65000",
            },
        )
        self.assertIn("恐慌指數", brief["editorial_lead"])
        self.assertNotIn("多空博弈白熱化", brief["editorial_lead"])
        self.assertEqual(brief["title"], brief["editorial_lead"][:32])

    def test_slide_narration_metrics_detects_thin_and_missing_slides(self):
        metrics = _slide_narration_metrics(
            "[SLIDE_1]男：這一頁有足夠的完整口播內容。"
            "[SLIDE_2]女：短。",
            3,
        )
        self.assertEqual([item["slide_number"] for item in metrics], [1, 2, 3])
        self.assertGreater(metrics[0]["spoken_chars"], metrics[1]["spoken_chars"])
        self.assertEqual(metrics[2]["spoken_chars"], 0)

    def test_spoken_character_count_ignores_whitespace(self):
        # 唯一口徑 spoken_char_count：去空白，也去角色前綴與標記
        # （第五輪統一計數；舊版只去空白，會把「男：」「女：」算進字數）。
        self.assertEqual(_spoken_chars("男：BTC 上漲\n女：風險仍在"), len("BTC上漲風險仍在"))
        self.assertEqual(_spoken_chars("[SLIDE_1]男：BTC 上漲"), len("BTC上漲"))


if __name__ == "__main__":
    unittest.main()
