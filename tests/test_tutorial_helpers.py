"""Regression tests for tutorial-script helpers."""

import inspect
import unittest

import build_special_topic

from scripts.tutorial import (
    _dialogue_lines,
    _json_object,
    _normalize_tutorial,
    _structured_tutorial_cards,
    _tutorial_char_count,
)


class TutorialHelperTests(unittest.TestCase):
    def test_json_object_accepts_markdown_fences(self):
        raw = "```json\n{\"title\": \"BTC\"}\n```"
        self.assertEqual(_json_object(raw), {"title": "BTC"})

    def test_dialogue_lines_keep_only_supported_host_lines(self):
        lines = _dialogue_lines("男：位元汪談長期持有\n旁白：略過\n女：以太喵談生態")
        self.assertEqual([line["role"] for line in lines], ["男", "女"])
        self.assertIn("比特汪", lines[0]["text"])

    def test_tutorial_char_count_ignores_whitespace(self):
        self.assertEqual(
            _tutorial_char_count([{"narration": "男：比特 汪\n女：以太喵"}]),
            len("男：比特汪女：以太喵"),
        )

    def test_structured_tutorial_cards_preserve_visual_intent(self):
        cards = [
            {
                "card_title": f"核心知識完整標題{index}",
                "hero_stat": "UTXO 機制",
                "bullet_points": ["交易輸入欄位說明", "未花費輸出欄位說明"],
                "visual_type": "illustration",
                "composition": "side_panel",
                "visual_query": "bitcoin UTXO transaction flow editorial illustration",
                "visual_prompt": "clean diagram of transaction inputs and outputs",
                "motion": "pan_right",
                "overlay_text": "每筆交易都消耗輸入",
                "emphasis_words": ["輸入", "輸出"],
                "lines": [{"role": "男", "text": "這是一段完整的教學口播。"}],
            }
            for index in range(8)
        ]
        result = _structured_tutorial_cards(
            {"cards": cards}, [{"title": "UTXO", "narration": "教學內容"}], {"title": "UTXO"}
        )
        self.assertEqual(len(result), 8)
        self.assertEqual(result[0]["visual_type"], "illustration")
        self.assertEqual(result[0]["composition"], "side_panel")
        self.assertEqual(result[0]["motion"], "pan_right")
        self.assertEqual(result[0]["overlay_text"], "每筆交易都消耗輸入")
        self.assertEqual(result[0]["emphasis_words"], ["輸入", "輸出"])

    def test_normalize_tutorial_supplies_safe_fallback(self):
        lesson = {
            "ep_id": "EP01",
            "series": "基礎",
            "title": "比特幣基本概念",
            "core_concepts": ["UTXO"],
        }
        result = _normalize_tutorial({}, lesson)
        self.assertEqual(result["lesson_title"], "比特幣基本概念")
        self.assertEqual(len(result["sections"]), 1)
        self.assertGreaterEqual(len(result["short_lines"]), 2)

    def test_tutorial_publish_bundle_marks_missing_shorts_as_optional(self):
        source = inspect.getsource(build_special_topic._write_tutorial_publish_bundle)
        self.assertIn('short_video_path=rendered.get("short_path")', source)
        self.assertNotIn('short_video_path="tutorial_short.mp4"', source)


if __name__ == "__main__":
    unittest.main()
