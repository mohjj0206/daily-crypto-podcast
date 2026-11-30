"""Offline regression tests for Mini Story schema normalization."""

import json
import unittest

from scripts.story_schema import (
    MAX_LINE_CHARS,
    _clean_text,
    _fallback_story,
    _normalize_chart,
    _normalize_metrics,
    _normalize_story,
)


class StorySchemaTests(unittest.TestCase):
    def test_clean_text_normalizes_host_name_and_brand_noise(self):
        cleaned = _clean_text("位元汪談市場，投資家富士")
        self.assertIn("比特汪", cleaned)
        self.assertNotIn("位元汪", cleaned)
        self.assertNotIn("投資家富士", cleaned)

    def test_metrics_hide_template_labels_and_require_sources_when_requested(self):
        raw = [
            {"label": "本頁解讀", "value": "資金流向改變"},
            {"label": "BTC 現價", "value": "$65,000", "source": "CoinGecko"},
            {"label": "ETH 現價", "value": "$3,200"},
        ]
        metrics = _normalize_metrics(raw)
        self.assertEqual(metrics[0]["label"], "")
        self.assertEqual(len(_normalize_metrics(raw, require_source=True)), 1)
        self.assertEqual(_normalize_metrics([{"label": "空值", "value": ""}]), [])

    def test_chart_requires_two_numeric_points_and_optional_source(self):
        chart = {
            "title": "BTC 與 ETH",
            "labels": ["BTC", "ETH", "忽略"],
            "values": [65000, 3200, "not-a-number"],
            "source": "來源 A",
        }
        result = _normalize_chart(chart)
        self.assertEqual(len(result["points"]), 2)
        self.assertIsNone(_normalize_chart({**chart, "source": ""}, require_source=True))
        self.assertIsNone(_normalize_chart({**chart, "values": [65000]}))

    def test_story_normalization_filters_empty_slides_and_bounds_lines(self):
        raw = {
            "topic_title": "BTC 研究",
            "opening": [{"role": "男", "text": "位元汪開場"}],
            "slides": [
                {"big": "空白頁", "lines": [], "dialogue": [{"role": "男", "text": "略過"}]},
                {
                    "big": "BTC 現價",
                    "lines": ["市場焦點這句很長超過原本十四字上限仍須完整保留", "數據觀察"],
                    "dialogue": [{"role": "女", "text": "這裡有一個可驗證的數據。"}],
                },
            ],
        }
        result = _normalize_story(json.dumps(raw), [], {})
        self.assertEqual(result["topic_title"], "BTC 研究")
        self.assertEqual(len(result["slides"]), 1)
        self.assertEqual(result["slides"][0]["lines"][0], "市場焦點這句很長超過上限")
        self.assertIn("比特汪", result["opening"][0][1])

    def test_story_normalization_preserves_long_title_and_full_slide_text(self):
        raw = {
            "topic_title": "2026年重大安控考驗：Orchid 升級",
            "opening": [{"role": "男", "text": "今天來看安全升級。"}],
            "slides": [{
                "big": "2026年重大安控考驗：Orchid",
                "lines": ["Ironwood 新池強化供給安全，並改善驗證者風險。"],
                "dialogue": [{"role": "女", "text": "這是完整的一句口播。"}],
            }],
        }
        result = _normalize_story(json.dumps(raw), [], {})
        self.assertEqual(result["slides"][0]["big"], "2026年重大安控考驗：Orchid")
        self.assertEqual(result["slides"][0]["lines"][0], "Ironwood 新池強化供給安全，並改善驗證者風險。")

    def test_fallback_story_is_nonempty(self):
        story = _fallback_story([{"title": "BTC ETF 資金流"}], {})
        self.assertTrue(story["slides"])
        self.assertIn("BTC ETF", story["topic_title"])
        self.assertIn("他喵的", story["slides"][0]["dialogue"][0][1])


if __name__ == "__main__":
    unittest.main()
