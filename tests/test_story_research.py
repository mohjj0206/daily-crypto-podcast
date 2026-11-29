"""Offline tests for Mini Story research parsing and schema normalization."""

import json
import unittest

from build_minimal_story import (
    CHATGPT_FILENAMES,
    CHATGPT_MIN_CHARS,
    MAX_LINE_CHARS,
    MAX_LINES_PER_SLIDE,
    TARGET_MAX_CHARS,
    TARGET_MIN_CHARS,
    _clean_text,
)
from scripts.story_research import (
    _custom_target_range,
    _extract_source_section_blocks,
    _extract_source_sections,
    _parse_story_json,
    _section_coverage_keywords,
    _section_covered_by_content,
)
from scripts.story_schema import (
    MAX_LINE_CHARS as SCHEMA_MAX_LINE_CHARS,
    MAX_LINES_PER_SLIDE as SCHEMA_MAX_LINES_PER_SLIDE,
    _fallback_story,
    _normalize_chart,
    _normalize_metrics,
    _normalize_story,
)


class StoryResearchTests(unittest.TestCase):
    def test_extracts_primary_chapters_and_stops_at_sources(self):
        material = (
            "# 比特幣研究\n"
            "## 導言\n"
            "# 第一篇｜成本斷層\n"
            "章節正文\n"
            "# 第二篇｜休眠地址\n"
            "第二章正文\n"
            "## 研究來源與資料使用說明\n"
            "# 不應納入的來源章節\n"
        )
        self.assertEqual(
            _extract_source_sections(material),
            ["第一篇｜成本斷層", "第二篇｜休眠地址"],
        )

    def test_section_coverage_requires_real_spoken_content(self):
        title = "第一篇｜長期持有者成本結構"
        self.assertIn("長期", _section_coverage_keywords(title))
        slides = [{
            "big": "成本結構",
            "lines": [],
            "dialogue": [{"text": "長期持有者的成本結構會影響市場供給。" * 8}],
        }]
        covered, matched = _section_covered_by_content(title, slides)
        self.assertTrue(covered)
        self.assertTrue(matched)

    def test_target_length_scales_with_source_size(self):
        self.assertEqual(_custom_target_range("x" * 7000), (2600, 3400))
        self.assertEqual(_custom_target_range("x" * 12000), (3500, 4800))
        self.assertEqual(_custom_target_range("x" * 22000), (4500, 6200))
        self.assertEqual(_custom_target_range("x" * 40000), (5500, 7500))

    def test_extracts_only_requested_h1_source_blocks(self):
        material = (
            "# 第一篇｜供給\n第一章內容\n"
            "# 第二篇｜需求\n第二章內容\n"
        )
        result = _extract_source_section_blocks(material, ["第二篇｜需求"])
        self.assertIn("第二章內容", result)
        self.assertNotIn("第一章內容", result)

    def test_json_parser_accepts_object_and_rejects_non_object(self):
        self.assertEqual(_parse_story_json('{"slides": []}'), {"slides": []})
        with self.assertRaises(ValueError):
            _parse_story_json("[1, 2, 3]")


class MiniStoryConfigurationTests(unittest.TestCase):
    def test_story_configuration_is_present(self):
        self.assertEqual((TARGET_MIN_CHARS, TARGET_MAX_CHARS), (2600, 3400))
        self.assertEqual((MAX_LINES_PER_SLIDE, MAX_LINE_CHARS), (4, 14))
        self.assertIn("CHATGPT.TXT", CHATGPT_FILENAMES)
        self.assertEqual(CHATGPT_MIN_CHARS, 100)

    def test_speaker_name_cleanup_has_its_regex(self):
        self.assertEqual(_clean_text("位元汪"), "比特汪")


class StorySchemaTests(unittest.TestCase):
    def test_metrics_and_charts_require_source_when_requested(self):
        metric = {"label": "鏈上交易量", "value": "120", "detail": "日均筆數"}
        self.assertEqual(_normalize_metrics([metric], require_source=True), [])
        metric["source"] = "研究稿原文支持這個數字"
        self.assertEqual(len(_normalize_metrics([metric], require_source=True)), 1)

        chart = {"labels": ["A", "B"], "values": [1, 2], "title": "比較"}
        self.assertIsNone(_normalize_chart(chart, require_source=True))
        chart["source"] = "原始資料比較"
        self.assertEqual(len(_normalize_chart(chart, require_source=True)["points"]), 2)

    def test_story_schema_limits_slide_text_and_preserves_sourced_data(self):
        raw = json.dumps({
            "topic_title": "測試主題",
            "opening": [{"role": "男", "text": "位元汪開場"}],
            "slides": [{
                "big": "供給結構",
                "lines": [
                    "第一個很長的分析重點文字",
                    "第二個很長的分析重點文字",
                    "第三個很長的分析重點文字",
                    "第四個很長的分析重點文字",
                    "第五個不應保留的重點",
                ],
                "metrics": [{"label": "供給量", "value": "100", "source": "原始研究"}],
                "chart": {
                    "title": "供給比較",
                    "labels": ["A", "B"],
                    "values": [1, 2],
                    "source": "原始研究",
                },
                "dialogue": [{"role": "男", "text": "位元汪說明供給結構"}],
            }],
        }, ensure_ascii=False)
        story = _normalize_story(raw, [], {})
        slide = story["slides"][0]
        self.assertEqual(len(slide["lines"]), SCHEMA_MAX_LINES_PER_SLIDE)
        self.assertTrue(
            all(len(line) <= SCHEMA_MAX_LINE_CHARS for line in slide["lines"])
        )
        self.assertEqual(story["opening"][0][1], "比特汪開場")
        self.assertEqual(slide["metrics"][0]["source"], "原始研究")
        self.assertEqual(len(slide["chart"]["points"]), 2)

    def test_fallback_story_always_returns_a_valid_minimum_structure(self):
        story = _fallback_story([], {})
        self.assertTrue(story["slides"])
        self.assertTrue(story["opening"])


if __name__ == "__main__":
    unittest.main()
