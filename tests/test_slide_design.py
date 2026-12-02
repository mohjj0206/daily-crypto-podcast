"""Regression tests for structured, backwards-compatible daily slide designs."""
import inspect
import unittest

from media import main_renderer

from media.slide_design import (
    build_metric_cards_markup,
    build_news_highlight_markup,
    build_versus_split_markup,
    normalize_slide_design,
)


class SlideDesignTests(unittest.TestCase):
    def test_main_renderer_forwards_explicit_layout_selection(self):
        source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn('"_layout_type_explicit": planned_item.get("_layout_type_explicit", False)', source)

    def test_missing_or_invalid_layout_falls_back_without_raising(self):
        result = normalize_slide_design({"title": "BTC 市場結構", "layout_type": "unknown"})
        self.assertEqual(result["layout_type"], "quote_impact")
        self.assertEqual(result["layout"], "impact_quote")
        self.assertEqual(normalize_slide_design(None)["layout_type"], "quote_impact")

    def test_existing_chart_and_process_layouts_are_preserved(self):
        chart = normalize_slide_design({"layout": "chart_spotlight", "chart": "bars"})
        process = normalize_slide_design({"layout": "timeline_steps"})
        self.assertEqual(chart["layout"], "chart_spotlight")
        self.assertEqual(process["layout"], "timeline_steps")

    def test_inferred_layout_type_does_not_override_legacy_chart_or_timeline_layout(self):
        for legacy in ("chart_spotlight", "timeline_steps"):
            inferred = normalize_slide_design({"layout": legacy})
            round_trip = normalize_slide_design({**inferred, "layout": legacy})
            self.assertFalse(inferred["_layout_type_explicit"])
            self.assertEqual(round_trip["layout"], legacy)

    def test_quote_layout_keeps_speaker_and_asset_tags(self):
        design = normalize_slide_design({
            "layout_type": "quote_impact",
            "visual_elements": {"quote": "BTC 的關鍵轉折", "speaker_tag": "以太喵", "asset_tag": "BTC"},
        })
        self.assertEqual(design["visual_elements"]["speaker_tag"], "以太喵")
        self.assertEqual(design["visual_elements"]["asset_tag"], "BTC")

    def test_versus_split_validates_both_sides_and_escapes_html(self):
        design = normalize_slide_design({
            "layout_type": "versus_split",
            "highlight_keywords": ["BTC"],
            "visual_elements": {
                "left_title": "風險", "left_points": ["<script>不確定</script>"],
                "right_title": "支持", "right_points": ["BTC 需求增加"],
            },
        })
        markup, count = build_versus_split_markup(design["visual_elements"], design["highlight_keywords"])
        self.assertEqual(count, 2)
        self.assertIn("&lt;script&gt;", markup)
        self.assertIn('class="reveal-node"', markup)
        self.assertIn("grid-template-columns:minmax(0,1fr) auto minmax(0,1fr)", markup)
        self.assertNotIn("<script>", markup)

    def test_news_highlight_has_staged_reveal_nodes_and_safe_keywords(self):
        design = normalize_slide_design({
            "layout_type": "news_highlight",
            "title": "監管新規",
            "highlight_keywords": ["監管"],
            "visual_elements": {"source": "官方公告", "headline": "監管新規公布", "excerpt": "市場需重新評估", "takeaway": "觀察後續細則"},
        })
        markup, count = build_news_highlight_markup(design["visual_elements"], design["highlight_keywords"])
        self.assertEqual(count, 3)
        self.assertIn('class="news-marker"', markup)
        self.assertEqual(markup.count("reveal-node"), 3)

    def test_news_layout_requires_source_headline_and_evidence(self):
        markup, count = build_news_highlight_markup(
            {"headline": "監管新規公布", "excerpt": "市場需重新評估"}, []
        )
        self.assertEqual(markup, "")
        self.assertEqual(count, 0)

    def test_metric_cards_are_bounded_to_four_and_revealed_individually(self):
        design = normalize_slide_design({
            "layout_type": "metric_cards",
            "visual_elements": {"cards": [
                {"label": "BTC", "value": "$90,000", "trend": "+2%"},
                {"label": "ETH", "value": "$3,000", "trend": "-1%"},
                {"label": "MVRV", "value": "1.8"},
                {"label": "情緒", "value": "45"},
                {"label": "超出上限", "value": "不應出現"},
            ]},
        })
        markup, count = build_metric_cards_markup(design["visual_elements"], [])
        self.assertEqual(count, 4)
        self.assertEqual(markup.count('class="metric-card reveal-node"'), 4)
        self.assertNotIn("不應出現", markup)

    def test_metric_cards_require_at_least_two_valid_cards(self):
        markup, count = build_metric_cards_markup(
            {"cards": [{"label": "BTC", "value": "$90,000"}]}, []
        )
        self.assertEqual(markup, "")
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
