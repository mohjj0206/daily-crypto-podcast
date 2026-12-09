"""Offline tests for Mini Story research material parsing."""

import unittest

from scripts.story_research import (
    _custom_target_range,
    _extract_source_section_blocks,
    _extract_source_sections,
    _parse_story_json,
    _section_coverage_keywords,
    _section_covered_by_content,
    _section_covered_by_tagged_slides,
    build_transcript_story_data,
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

    def test_book_intro_is_required_when_transcript_has_dedicated_book_intro(self):
        material = "\\n".join([
            "【書本簡介】",
            "主持人 A：本集要介紹這本書的背景與作者。",
            "主持人 B：我們也會說明本書的核心主張。",
            "第一幕：作者與產業背景",
            "主持人 A：第一幕的完整口播內容。",
            "主持人 B：補充第一幕的分析。",
            "第二幕：產業發展與市場影響",
            "主持人 A：第二幕的完整口播內容。",
            "主持人 B：補充第二幕的分析。",
        ])
        self.assertEqual(
            _extract_source_sections(material),
            ["書本簡介", "第一幕：作者與產業背景", "第二幕：產業發展與市場影響"],
        )

    def test_editorial_appendices_are_not_required_as_spoken_chapters(self):
        material = (
            "二十七、主要風險\n"
            "風險內容。\n"
            "二十八、本集口播的故事線：整理敘事\n"
            "製作備註。\n"
            "二十九、編輯提醒：不可誇大\n"
            "編輯提醒內容。\n"
            "三十、資料口徑與截至研究日的關鍵數據\n"
            "資料口徑。\n"
            "三十一、參考資料與原始來源\n"
            "來源清單。\n"
            "三十二、最後結論：核心考驗\n"
            "結論內容。\n"
            "三十八、觀眾最常問的十個問題：答案方向\n"
            "FAQ。\n"
        )
        self.assertEqual(
            _extract_source_sections(material),
            ["二十七、主要風險", "三十二、最後結論：核心考驗"],
        )

    def test_section_coverage_requires_real_spoken_content(self):
        title = "第一篇｜長期持有者成本結構"
        self.assertIn("長期", _section_coverage_keywords(title))
        slides = [{
            "big": "成本結構",
            "lines": [],
            "dialogue": [{"text": "長期持有者的成本結構會影響市場供給。" * 30}],
        }]
        covered, matched = _section_covered_by_content(title, slides)
        self.assertTrue(covered)
        self.assertTrue(matched)

    def test_related_short_slides_can_accumulate_real_chapter_coverage(self):
        title = "第一篇｜長期持有者成本結構"
        passage = "長期持有者的成本結構會影響市場供給與賣壓判斷。" * 12
        slides = [
            {"big": "長期持有者成本", "lines": [], "dialogue": [{"text": passage}]},
            {"big": "成本結構與供給", "lines": [], "dialogue": [{"text": passage}]},
        ]
        covered, matched = _section_covered_by_content(title, slides)
        self.assertTrue(covered)
        self.assertTrue(matched)

    def test_unrelated_short_slides_cannot_combine_to_fake_chapter_coverage(self):
        title = "第一篇｜長期持有者成本結構"
        slides = [
            {"big": "市場背景", "lines": [], "dialogue": [{"text": "長期持有者的觀察。" * 15}]},
            {"big": "其他議題", "lines": [], "dialogue": [{"text": "成本結構可能影響供給。" * 15}]},
        ]
        covered, _ = _section_covered_by_content(title, slides)
        self.assertFalse(covered)

    def test_tagged_coverage_rejects_a_slide_shared_by_many_chapters(self):
        first = "第一篇｜長期持有者成本結構"
        second = "第二篇｜交易所流入與市場供給"
        shared_dialogue = "長期持有者成本結構與交易所流入都會影響市場供給。" * 80
        slides = [{
            "big": "市場供給",
            "lines": [],
            "source_sections": [first, second],
            "dialogue": [{"text": shared_dialogue}],
        }]
        self.assertFalse(
            _section_covered_by_tagged_slides(first, slides, [first, second])[0]
        )
        self.assertFalse(
            _section_covered_by_tagged_slides(second, slides, [first, second])[0]
        )

    def test_tagged_coverage_requires_an_explicit_dedicated_chapter_slide(self):
        title = "第一篇｜長期持有者成本結構"
        passage = "長期持有者的成本結構會影響市場供給與賣壓判斷。" * 30
        slides = [{
            "big": "成本結構",
            "lines": [],
            "source_sections": [title],
            "dialogue": [{"text": passage}],
        }]
        self.assertTrue(
            _section_covered_by_tagged_slides(title, slides, [title])[0]
        )
        self.assertFalse(
            _section_covered_by_tagged_slides(title, [
                {"big": "成本結構", "lines": [], "dialogue": [{"text": passage}]}
            ], [title])[0]
        )

    def test_target_length_scales_with_source_size(self):
        self.assertEqual(_custom_target_range("x" * 7000), (3000, 10000))
        self.assertEqual(_custom_target_range("x" * 12000), (3000, 10000))
        self.assertEqual(_custom_target_range("x" * 22000), (3000, 10000))
        self.assertEqual(_custom_target_range("x" * 40000), (3000, 10000))

    def test_detects_real_spoken_act_chapters_but_not_outline(self):
        material = "\n".join([
            "第一幕：大綱描述，不是逐字稿",
            "第二幕：另一段大綱",
            "第一幕：真正的第一幕",
            "主持人 A：",
            "這是第一幕的完整口播內容。" * 40,
            "主持人 B：",
            "這是第二段主持人內容。" * 40,
            "第二幕：真正的第二幕",
            "主持人 A：",
            "第二幕也有足夠長度的原始口播內容。" * 40,
        ])
        sections = _extract_source_sections(material)
        self.assertEqual(sections, ["第一幕：真正的第一幕", "第二幕：真正的第二幕"])

    def test_extracts_and_parses_host_aliases_in_authored_transcript(self):
        first = "這是比特汪完整的逐字稿內容，必須保留。 " * 45
        second = "這是以太喵完整的逐字稿內容，也必須保留。 " * 45
        material = "\n".join([
            "第一幕：含主持人角色別名的逐字稿",
            "主持人 A（比特汪）：",
            first,
            "主持人 B（以太喵）：",
            second,
            "第二幕：第二段逐字稿",
            "主持人 A（比特汪）：",
            first,
            "主持人 B（以太喵）：",
            second,
        ])
        self.assertEqual(
            _extract_source_sections(material),
            ["第一幕：含主持人角色別名的逐字稿", "第二幕：第二段逐字稿"],
        )
        data = build_transcript_story_data(material)
        self.assertEqual(data["_transcript_act_count"], 2)
        self.assertGreater(data["_transcript_spoken_chars"], 3600)
        emitted = "".join(
            line["text"].replace(" ", "")
            for slide in data["slides"]
            for line in slide["dialogue"]
        )
        expected = (first + second + first + second).replace(" ", "")
        self.assertEqual(emitted, expected)
        self.assertEqual(
            {line["role"] for slide in data["slides"] for line in slide["dialogue"]},
            {"男", "女"},
        )

    def test_builds_scene_data_from_authored_transcript_without_rewriting(self):
        first = "這是一段不能被摘要或刪除的原始主持人口播內容。" * 50
        second = "這是另一位主持人的完整原始口播內容，也必須逐字保留。" * 50
        material = "\n".join([
            "主題：比特幣量子風險研究",
            "第一幕：量子風險的核心問題",
            "主持人 A：",
            first,
            "主持人 B：",
            second,
            "第二幕：熊市與長期 DCA",
            "主持人 A：",
            first,
            "主持人 B：",
            second,
        ])
        data = build_transcript_story_data(material)
        spoken = " ".join(
            item["text"]
            for slide in data["slides"]
            for item in slide["dialogue"]
        )
        self.assertEqual(data["_transcript_act_count"], 2)
        self.assertEqual(data["_transcript_spoken_chars"], len(first) * 2 + len(second) * 2)
        compact_spoken = spoken.replace(" ", "")
        self.assertIn(first, compact_spoken)
        self.assertIn(second, compact_spoken)
        self.assertTrue(all(len(slide["source_sections"]) == 1 for slide in data["slides"]))

    def test_current_chatgpt_script_keeps_all_authored_spoken_acts(self):
        from pathlib import Path

        script_path = Path(__file__).resolve().parents[1] / "CHATGPT.TXT"
        material = script_path.read_text(encoding="utf-8-sig")
        data = build_transcript_story_data(material)
        required_sections = _extract_source_sections(material)
        produced_sections = list(dict.fromkeys(
            slide["source_sections"][0] for slide in data["slides"]
        ))
        self.assertEqual(data["_transcript_act_count"], len(required_sections))
        self.assertGreater(data["_transcript_spoken_chars"], 1000)
        self.assertEqual(produced_sections, required_sections)

    def test_extracts_only_requested_h1_source_blocks(self):
        material = (
            "# 第一篇｜供給\n第一章內容\n"
            "# 第二篇｜需求\n第二章內容\n"
        )
        result = _extract_source_section_blocks(material, ["第二篇｜需求"])
        self.assertIn("第二章內容", result)
        self.assertNotIn("第一章內容", result)

    def test_extracts_requested_legacy_chapter_blocks(self):
        material = (
            "《研究稿》\n"
            "一、第一個章節：核心問題\n"
            "第一章正文第一段。\n"
            "第一章正文第二段。\n"
            "════════════════════════════════\n"
            "二、第二個章節：技術機制\n"
            "第二章正文內容。\n"
            "三、第三個章節：風險\n"
            "第三章正文內容。\n"
            "════════════════════════════════\n"
            "研究來源與資料使用說明\n"
            "來源資料不應納入補寫。\n"
        )
        result = _extract_source_section_blocks(
            material,
            ["一、第一個章節：核心問題", "三、第三個章節：風險"],
        )
        self.assertIn("第一章正文第一段", result)
        self.assertIn("第三章正文內容", result)
        self.assertNotIn("第二章正文內容", result)
        self.assertNotIn("來源資料不應納入", result)

    def test_json_parser_accepts_object_and_rejects_non_object(self):
        self.assertEqual(_parse_story_json('{"slides": []}'), {"slides": []})
        with self.assertRaises(ValueError):
            _parse_story_json("[1, 2, 3]")

    def test_json_parser_unwraps_single_object_array_returned_by_model(self):
        self.assertEqual(
            _parse_story_json('[{"topic_title": "測試", "slides": []}]'),
            {"topic_title": "測試", "slides": []},
        )

    def test_json_parser_rejects_multi_object_array(self):
        with self.assertRaises(ValueError):
            _parse_story_json('[{"slides": []}, {"slides": []}]')

    def test_excludes_source_and_production_note_sections_from_narration_audit(self):
        material = (
            "一、核心事件\n事件正文。\n"
            "二、主要資料來源與可追溯連結\n來源清單。\n"
            "三、寫稿與製片注意事項\n製作提醒。\n"
        )
        self.assertEqual(_extract_source_sections(material), ["一、核心事件"])


if __name__ == "__main__":
    unittest.main()
