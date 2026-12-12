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

    def test_range_chart_renders_zone_bar_with_boundary_ticks(self):
        from media.story_slides import _range_chart_markup, resolve_story_layout_variant

        slide = {
            "big": "冷熱區間：低於 1、高於 3.5，各自代表什麼",
            "lines": ["平均虧損：熊市末段常出現", "溫和獲利：復甦盤整", "獲利偏高：留意賣壓", "極端獲利：頂部附近"],
            "flow_steps": [],
            "dialogue": [],
            "layout": "comparison",
            "metrics": [],
            "range_chart": {
                "boundaries": [1, 2.4, 3.5],
                "edge_left": "＜1",
                "edge_right": "＞3.5",
                "zones": [
                    {"label": "平均虧損"},
                    {"label": "溫和獲利"},
                    {"label": "獲利偏高"},
                    {"label": "極端獲利"},
                ],
            },
        }
        markup = _range_chart_markup(slide)
        self.assertIn("range-chart", markup)
        for label in ("平均虧損", "溫和獲利", "獲利偏高", "極端獲利"):
            self.assertIn(label, markup)
        for tick in ("1", "2.4", "3.5"):
            self.assertIn(f">{tick}<", markup)
        # I3：區間圖改走 comparison 版式（巨大數字對照），不再推回 evidence。
        self.assertEqual(resolve_story_layout_variant(slide), "comparison")
        rendered = _slide_html(slide, [0.0, 3.0], None, 4, slide_duration=8.0)
        self.assertIn("range-chart", rendered)
        self.assertIn("layout-comparison", rendered)

    def test_range_chart_markup_is_empty_without_a_valid_spec(self):
        from media.story_slides import _range_chart_markup

        self.assertEqual(_range_chart_markup({"big": "標題"}), "")
        self.assertEqual(
            _range_chart_markup({"range_chart": {"boundaries": [1], "zones": [{"label": "只有一區"}]}}),
            "",
        )

    def test_dense_and_long_copy_switch_to_single_readable_column(self):
        dense = _slide_html(
            {
                "big": "量子運算的安全影響",
                "lines": ["第一個完整證據與來源", "第二個完整證據與限制", "第三個完整證據與後續觀察"],
                "layout": "comparison",
                "metrics": [],
            },
            [0.0, 2.0, 4.0],
            None,
            2,
            slide_duration=8.0,
        )
        self.assertIn("content-dense", dense)
        self.assertIn(".stage.content-dense .insights", dense)
        long_copy = _slide_html(
            {
                "big": "量子威脅",
                "lines": ["這是一段較長的中文說明，必須完整換行並保留足夠的閱讀尺寸，不可擠進狹窄卡片。"],
                "layout": "timeline",
                "metrics": [],
            },
            [0.0],
            None,
            3,
            slide_duration=8.0,
        )
        self.assertIn("content-long", long_copy)
        self.assertIn(".stage.content-long .insight > span", long_copy)

    def test_revideo_explicitly_wraps_cjk_text_before_creating_text_nodes(self):
        from pathlib import Path
        source = Path('revideo_engine/src/scenes/episode.tsx').read_text(encoding='utf-8')
        self.assertIn('const wrapForBox =', source)
        self.assertIn('{wrapForBox(title, 1580, titleFontSize, 2)}', source)
        self.assertIn('const headingRef = createRef<Txt>()', source)
        self.assertIn('const detailRef = detail ? createRef<Txt>() : null', source)
        self.assertIn('textWrap={false}', source)
        self.assertNotIn('const cardText =', source)
        self.assertIn('Math.min(360, gap ? gap - 40 : 620), 42, 3', source)
        # MVRV S1：舊版逐字換行把 MVRV 拆成 MV／RV、evergreen 拆成 e／vergreen。
        # wrapForBox 必須按詞切分（英數字串不可拆），且標題-only 卡片可用 4 行。
        self.assertIn('const TOKEN_RE =', source)
        self.assertIn('const NO_LINE_START =', source)
        self.assertIn('headingMaxLines', source)
        self.assertIn('addCard(x, 45, width, 360,', source)


if __name__ == "__main__":
    unittest.main()
