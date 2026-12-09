"""Regression tests for Mini Story slide text wrapping and composition rhythm."""
import unittest

from media.story_slides import _slide_html, dedupe_slide_lines


class StorySlideTextLayoutTests(unittest.TestCase):
    def test_near_duplicate_headline_is_removed_from_visual_copy(self):
        lines = dedupe_slide_lines(
            "公鑰是否曝光決定風險類型",
            [
                "公鑰是否曝光，決定風險類型",
                "公鑰曝光後，風險會隨地址類型而不同",
            ],
        )
        self.assertEqual(lines, ["公鑰曝光後，風險會隨地址類型而不同"])

    def test_rendered_slide_has_final_flex_child_wrapping_guard(self):
        rendered = _slide_html(
            {
                "big": "公鑰是否曝光，決定風險類型",
                "lines": [
                    "支持論點：研究拆解量子公鑰暴露與 P2MR 草案",
                    "反方檢驗：舊地址使用也會增加長期暴露",
                ],
                "flow_steps": [],
                "dialogue": [],
                "layout": "comparison",
                "metrics": [],
            },
            [0.0, 3.0],
            None,
            2,
            slide_duration=8.0,
        )
        self.assertIn("flex:1 1 100%!important", rendered)
        self.assertIn("overflow-wrap:anywhere!important", rendered)
        self.assertIn("height:auto!important", rendered)
        self.assertIn("layout-variant-1", rendered)
        self.assertLess(rendered.rfind("Final text-layout guard"), rendered.rfind("</style>"))

    def test_timeline_layout_uses_content_sized_responsive_columns(self):
        rendered = _slide_html(
            {
                "big": "遷移時間軸",
                "lines": ["先完成提案", "再等待正式標準", "最後才討論舊簽章退場"],
                "flow_steps": [],
                "dialogue": [],
                "layout": "timeline",
                "metrics": [],
            },
            [0.0, 2.0, 4.0],
            None,
            1,
            slide_duration=8.0,
        )
        self.assertIn("layout-timeline .insights", rendered)
        self.assertIn("min(100%,380px)", rendered)
        self.assertIn("layout-variant-0", rendered)

    def test_revideo_explicitly_wraps_cjk_text_before_creating_text_nodes(self):
        from pathlib import Path
        source = Path('revideo_engine/src/scenes/episode.tsx').read_text(encoding='utf-8')
        self.assertIn('const wrapForBox =', source)
        self.assertIn('{wrapForBox(title, 1580, titleFontSize, 2)}', source)
        self.assertIn('const headingRef = createRef<Txt>()', source)
        self.assertIn('const detailRef = detail ? createRef<Txt>() : null', source)
        self.assertIn('textWrap={false}', source)
        self.assertNotIn('const cardText =', source)
        self.assertIn('Math.min(360, gap ? gap - 40 : 620), 27, 5', source)


if __name__ == "__main__":
    unittest.main()
