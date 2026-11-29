"""Regression tests for tutorial-script helpers."""

import unittest

from scripts.tutorial import (
    _dialogue_lines,
    _json_object,
    _normalize_tutorial,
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


if __name__ == "__main__":
    unittest.main()
