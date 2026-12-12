"""Regression tests for deterministic Mini Story editorial planning."""
import unittest
import tempfile

from scripts.slide_planner import plan_transcript_slide
from scripts.story_research import build_transcript_story_data
from media.story_slides import _slide_html, dedupe_slide_lines, resolve_story_layout_variant
from media.visual_composition import build_visual_panel_markup


class SlidePlannerTests(unittest.TestCase):
    def test_comparison_is_selected_for_two_sided_reasoning(self):
        plan = plan_transcript_slide("市場風險", [{"text": "多頭認為需求增加會推升價格。然而，空頭認為供給壓力仍然存在。"}], 2)
        self.assertEqual(plan["layout"], "comparison")
        self.assertGreaterEqual(len(plan["lines"]), 2)

    def test_timeline_steps_render_as_timeline_not_generic_process(self):
        plan = plan_transcript_slide("市場演進", [{"text": "2023年初政策改變，此後資金流入，2024年末市場結構再次變化。"}], 2)
        self.assertEqual(resolve_story_layout_variant(plan), "timeline")

    def test_process_and_timeline_are_distinguished(self):
        process = plan_transcript_slide("驗證流程", [{"text": "首先發起交易，接著驗證簽章，最後寫入區塊。"}], 2)
        timeline = plan_transcript_slide("市場演進", [{"text": "2023年初政策改變，此後資金流入，2024年末市場結構再次變化。"}], 2)
        self.assertEqual(process["layout"], "process_flow")
        self.assertEqual(timeline["layout"], "timeline_steps")
        self.assertGreaterEqual(len(process["flow_steps"]), 2)

    def test_planner_caps_visual_copy_without_touching_narration(self):
        narration = "這是一段完整而且非常重要的原始旁白內容，不能因為投影片設計而遭到刪除或改寫。"
        plan = plan_transcript_slide("原稿章節", [{"role": "男", "text": narration}], 1)
        self.assertEqual(plan["chapter_title"], "原稿章節")
        self.assertLessEqual(len(plan["lines"]), 3)
        self.assertTrue(all(len(point) <= 38 for point in plan["lines"]))

    def test_transcript_is_split_into_editorial_beats_without_losing_spoken_text(self):
        first = "比特幣市場的供給結構正在發生變化，這個變化需要從長期持有者的行為開始理解。" * 20
        second = "然而，交易所流入不一定代表立即賣出，還需要搭配其他鏈上證據判斷。" * 12
        material = "\n".join([
            "主題：市場供給分析", "第一幕：供給與需求",
            "主持人 A：", first, "主持人 B：", second,
        ])
        data = build_transcript_story_data(material)
        self.assertGreater(len(data["slides"]), 1)
        spoken = "".join(item["text"] for slide in data["slides"] for item in slide["dialogue"])
        self.assertEqual(len(spoken), len(first) + len(second))
        self.assertFalse(any("（續）" in slide["big"] for slide in data["slides"][1:]))
        self.assertTrue(all(slide["chapter_title"] == "第一幕：供給與需求" for slide in data["slides"]))

    def test_visual_copy_does_not_repeat_the_slide_headline(self):
        self.assertEqual(
            dedupe_slide_lines("量子電腦的真正風險", [
                "量子電腦的真正風險",
                "真正的風險在簽章遷移",
                "量子電腦的真正風險仍需要長期研究",
            ]),
            ["真正的風險在簽章遷移"],
        )

    def test_broll_search_terms_are_not_rendered_as_visible_captions(self):
        with tempfile.NamedTemporaryFile() as clip:
            clip.write(b"test video bytes")
            clip.flush()
            rendered = build_visual_panel_markup(
                clip.name, title="bitcoin blockchain keyword search", show_caption=False
            )
        self.assertNotIn("bitcoin blockchain keyword search", rendered)
        self.assertNotIn("visual-panel__caption", rendered)

    def test_renderer_uses_cinematic_comparison_layout_without_card_surfaces(self):
        slide = {
            "big": "多空情境比較", "chapter_title": "第二幕：市場推演",
            "layout": "comparison", "lines": ["多頭需求增加", "空頭供給壓力"],
        }
        self.assertEqual(resolve_story_layout_variant(slide), "comparison")
        rendered = _slide_html(slide, [0, 3], None, "1", slide_duration=8)
        self.assertRegex(rendered, r'class="stage layout-comparison(?: layout-variant-[0-2])?(?: content-(?:dense|long))?"')
        self.assertIn("background:transparent!important", rendered)
        self.assertIn(".stage.layout-comparison .insights", rendered)
        self.assertIn('content:"VS"', rendered)
        self.assertIn(".stage.has-broll::after", rendered)
        self.assertIn("is-revealed", rendered)
        self.assertIn("broll.loop = false", rendered)
        self.assertNotIn('<div class="story-composition"', rendered)
        self.assertNotIn("chapter-kicker", rendered)


if __name__ == "__main__":
    unittest.main()
