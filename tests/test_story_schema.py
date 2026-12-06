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
                {"big": "空白頁", "lines": [], "dialogue": []},
                {
                    "big": "BTC 現價",
                    "lines": ["市場焦點這句很長超過上限", "數據觀察"],
                    "dialogue": [{"role": "女", "text": "這裡有一個可驗證的數據。"}],
                },
            ],
        }
        result = _normalize_story(json.dumps(raw), [], {})
        self.assertEqual(result["topic_title"], "BTC 研究")
        self.assertEqual(len(result["slides"]), 1)
        self.assertLessEqual(len(result["slides"][0]["lines"][0]), MAX_LINE_CHARS)
        self.assertIn("比特汪", result["opening"][0][1])

    def test_dialogue_only_slide_is_preserved_without_visual_copy(self):
        raw = {
            "topic_title": "不能遺失口播",
            "slides": [{
                "big": "完整章節標題",
                "lines": [],
                "dialogue": [{"role": "女", "text": "這段有完整的研究口播，即使沒有視覺文案也必須保留。"}],
                "source_sections": ["研究背景"],
            }],
        }
        result = _normalize_story(json.dumps(raw, ensure_ascii=False), [], {})
        self.assertEqual(len(result["slides"]), 1)
        self.assertTrue(result["slides"][0]["dialogue"])
        self.assertEqual(result["slides"][0]["lines"], ["完整章節標題"])
        self.assertEqual(result["slides"][0]["source_sections"], ["研究背景"])

    def test_story_normalization_preserves_tts_emotion_markers_in_dialogue(self):
        raw = {
            "topic_title": "語氣標記測試",
            "slides": [{
                "big": "風險與驚喜",
                "lines": ["風險必須說清楚"],
                "dialogue": [{
                    "role": "女",
                    "text": "[serious]這項風險不能忽略。\n[excited]但數據確實突破新高！",
                }],
            }],
        }
        dialogue = _normalize_story(json.dumps(raw, ensure_ascii=False), [], {})["slides"][0]["dialogue"][0][1]
        self.assertIn("[serious]", dialogue)
        self.assertIn("[excited]", dialogue)
        self.assertIn("風險不能忽略", dialogue)

    def test_story_normalization_preserves_complete_slide_copy(self):
        raw = {
            "topic_title": "完整主題",
            "opening": [{"role": "男", "text": "開場"}],
            "slides": [{
                "big": "2026年重大安控考驗: Orc",
                "lines": ["Ironwood 新池強化供給，可能改變流動性結構"],
                "metrics": [{"label": "完整指標名稱", "value": "完整數值與單位 USD 12,345",
                             "detail": "這段補充說明必須完整保留，不可在固定字數位置被切掉"}],
                "dialogue": [{"role": "女", "text": "完整口播"}]
            }]
        }
        slide = _normalize_story(json.dumps(raw, ensure_ascii=False), [], {})["slides"][0]
        self.assertEqual(slide["big"], "2026年重大安控考驗: Orc")
        self.assertEqual(slide["lines"][0], "Ironwood 新池強化供給，可能改變流動性結構")
        self.assertEqual(slide["metrics"][0]["value"], "完整數值與單位 USD 12,345")
        self.assertEqual(slide["metrics"][0]["detail"], "這段補充說明必須完整保留，不可在固定字數位置被切掉")

    def test_story_normalization_preserves_visual_storyboard_fields(self):
        raw = {
            "topic_title": "視覺分鏡測試",
            "slides": [{
                "big": "比特幣挖礦難度",
                "lines": ["算力變化影響出塊競爭"],
                "visual_type": "photo",
                "composition": "side_panel",
                "visual_query": "bitcoin mining difficulty adjustment editorial illustration",
                "visual_prompt": "isometric mining rigs and difficulty curve",
                "motion": "pan_left",
                "overlay_text": "難度會自動調整",
                "emphasis_words": ["難度", "算力"],
                "dialogue": [{"role": "男", "text": "口播內容"}],
            }],
        }
        slide = _normalize_story(json.dumps(raw, ensure_ascii=False), [], {})["slides"][0]
        self.assertEqual(slide["visual_type"], "photo")
        self.assertEqual(slide["composition"], "full_bleed")
        self.assertEqual(slide["visual_query"], "bitcoin mining difficulty adjustment editorial illustration")
        self.assertEqual(slide["motion"], "pan_left")
        self.assertEqual(slide["overlay_text"], "難度會自動調整")
        self.assertEqual(slide["emphasis_words"], ["難度", "算力"])

    def test_normalized_slide_separates_narration_from_visual_data(self):
        raw = {
            "topic_title": "資料分工",
            "slides": [{
                "big": "多空情境比較",
                "chapter_title": "第二幕：市場推演",
                "slide_type": "comparison",
                "lines": ["多頭需求增加", "空頭供給壓力"],
                "dialogue": [{"role": "男", "text": "先說明多頭，再分析空頭。"}],
                "source_sections": ["第二幕：市場推演"],
            }],
        }
        slide = _normalize_story(json.dumps(raw, ensure_ascii=False), [], {})["slides"][0]
        self.assertEqual(slide["chapter_title"], "第二幕：市場推演")
        self.assertEqual(slide["slide_type"], "comparison")
        self.assertEqual(slide["slide_points"], ["多頭需求增加", "空頭供給壓力"])
        self.assertEqual(slide["narration"][0]["text"], "先說明多頭，再分析空頭。")
        self.assertEqual(slide["visual_data"]["layout"], "comparison")
        self.assertEqual(slide["dialogue"][0][1], slide["narration"][0]["text"])

    def test_fallback_story_is_nonempty(self):
        story = _fallback_story([{"title": "BTC ETF 資金流"}], {})
        self.assertTrue(story["slides"])
        self.assertIn("BTC ETF", story["topic_title"])


if __name__ == "__main__":
    unittest.main()
