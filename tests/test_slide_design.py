"""Regression tests for structured, backwards-compatible daily slide designs."""
import inspect
import unittest

from media import main_renderer

from media.slide_design import (
    build_metric_cards_markup,
    build_process_flow_markup,
    build_timeline_markup,
    build_bar_comparison_markup,
    build_metric_spotlight_markup,
    build_news_highlight_markup,
    build_versus_split_markup,
    normalize_slide_design,
)


class SlideDesignTests(unittest.TestCase):
    def test_editorial_plan_marks_model_selected_layout_as_explicit(self):
        import script_writer
        source = inspect.getsource(script_writer)
        self.assertIn('if "layout_type" in item:', source)
        self.assertIn('slide["_layout_type_explicit"] = True', source)

    def test_explicit_timeline_layout_survives_legacy_layout_fallback(self):
        design = normalize_slide_design({
            "layout": "impact_quote",
            "layout_type": "timeline",
            "_layout_type_explicit": True,
            "visual_elements": {"events": [
                {"time": "週一", "title": "公告", "detail": "事件一"},
                {"time": "週二", "title": "執行", "detail": "事件二"},
            ]},
        })
        self.assertEqual(design["layout"], "timeline_visual")
        self.assertEqual(design["layout_type"], "timeline")

    def test_main_renderer_forwards_resolved_layout_as_explicit_type(self):
        source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn("resolved_layout_type = (", source)
        self.assertIn('"layout_type": resolved_layout_type', source)
        self.assertIn('"_layout_type_explicit": resolved_layout_explicit', source)

    def test_daily_renderer_replaces_repeated_quote_cards_when_evidence_supports_a_visual_layout(self):
        source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn("semantic_layout = presentation.assign_daily_layout(", source)
        self.assertIn("if layout in {\"impact_quote\", \"quote_impact\", \"quote\", \"hero\", \"summary\"}", source)
        self.assertIn("daily_layout_type_aliases.get(layout)", source)

    def test_main_renderer_preserves_distinct_daily_layout_ids(self):
        source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn('"bar_comparison": "bar_comparison"', source)
        self.assertIn('"metric_spotlight": "metric_spotlight"', source)
        self.assertIn('"news_highlight": "news_highlight"', source)
        self.assertNotIn('"bar_comparison": "data"', source)
        self.assertNotIn('"news_highlight": "evidence"', source)

    def test_main_renderer_forwards_explicit_layout_selection(self):
        source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn('"_layout_type_explicit": planned_item.get("_layout_type_explicit", False)', source)

    def test_long_slide_copy_never_ends_with_an_unmarked_mid_sentence_cut(self):
        from media.slide_design import _text
        value = "上一輪週期到近兩年才進場的中短期買家正在承受巨大的市場壓力，這是完整的補充說明。"
        clipped = _text(value, 18)
        self.assertLessEqual(len(clipped), 18)
        self.assertTrue(clipped.endswith(("。", "！", "？", "；", "：", "…")))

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

    def test_daily_metric_layouts_use_renderer_metrics_when_visual_cards_are_absent(self):
        cards = normalize_slide_design({
            "layout_type": "metric_cards",
            "_layout_type_explicit": True,
            "metrics": [
                {"label": "BTC", "value": "$90,000", "detail": "24H +2.0%"},
                {"label": "ETH", "value": "$3,000", "detail": "24H +1.0%"},
            ],
        })
        self.assertEqual(len(cards["visual_elements"]["cards"]), 2)
        self.assertEqual(cards["visual_elements"]["cards"][0]["label"], "BTC")
        spotlight = normalize_slide_design({
            "layout_type": "metric_spotlight",
            "_layout_type_explicit": True,
            "metrics": [{"label": "恐慌貪婪指數", "value": "42", "detail": "滿分 100"}],
        })
        self.assertEqual(spotlight["visual_elements"]["label"], "恐慌貪婪指數")
        self.assertEqual(spotlight["visual_elements"]["value"], "42")

    def test_daily_semantic_layout_aliases_do_not_collapse_to_quote_cards(self):
        cases = [
            ("process", "process_flow", {"steps": [
                {"label": "第一步", "detail": "資金進場"},
                {"label": "第二步", "detail": "資金轉移"},
            ]}),
            ("timeline", "timeline", {"events": [
                {"time": "週一", "title": "公告", "detail": "發布"},
                {"time": "週二", "title": "執行", "detail": "落地"},
            ]}),
            ("comparison", "versus_split", {"left_points": ["需求增加"], "right_points": ["供給增加"]}),
            ("quote", "quote_impact", {"quote": "核心結論"}),
            ("data", "metric_cards", {"cards": [
                {"label": "BTC", "value": "$90,000"},
                {"label": "ETH", "value": "$3,000"},
            ]}),
            ("metrics", "metric_cards", {"cards": [
                {"label": "BTC", "value": "$90,000"},
                {"label": "ETH", "value": "$3,000"},
            ]}),
            ("evidence", "news_highlight", {
                "source": "官方公告", "headline": "監管新規", "excerpt": "新規摘要",
                "takeaway": "後續觀察",
            }),
        ]
        for alias, expected, elements in cases:
            with self.subTest(alias=alias):
                result = normalize_slide_design({
                    "layout": alias, "title": "測試主題", "visual_elements": elements,
                })
                self.assertEqual(result["layout_type"], expected)

    def test_inferred_layout_type_does_not_override_legacy_chart_or_timeline_layout(self):
        for legacy in ("chart_spotlight", "timeline_steps"):
            inferred = normalize_slide_design({"layout": legacy})
            round_trip = normalize_slide_design({**inferred, "layout": legacy})
            self.assertFalse(inferred["_layout_type_explicit"])
            self.assertEqual(round_trip["layout"], legacy)

    def test_timeline_layout_builds_ordered_events_with_reveal_nodes(self):
        design = normalize_slide_design({
            "layout_type": "timeline",
            "title": "監管事件發展",
            "visual_elements": {"events": [
                {"time": "週一", "title": "草案公布", "detail": "監管機關提出新規"},
                {"time": "週三", "title": "市場反應", "detail": "交易量短線增加"},
                {"time": "週五", "title": "後續觀察", "detail": "等待正式細則"},
            ]},
        })
        markup, count = build_timeline_markup(design["visual_elements"], ["監管"])
        self.assertEqual(design["layout"], "timeline_visual")
        self.assertEqual(count, 3)
        self.assertEqual(markup.count("editorial-timeline-event reveal-node"), 3)
        self.assertIn("週一", markup)
        self.assertIn("news-marker", markup)

    def test_bar_comparison_only_accepts_comparable_numeric_values(self):
        design = normalize_slide_design({
            "layout_type": "bar_comparison",
            "visual_elements": {"bars": [
                {"label": "BTC", "value": 12.5, "unit": "%", "period": "同一週", "detail": "報酬率"},
                {"label": "ETH", "value": -4.0, "unit": "%", "period": "同一週", "detail": "報酬率"},
            ]},
        })
        markup, count = build_bar_comparison_markup(design["visual_elements"], [])
        self.assertEqual(design["layout"], "bar_comparison")
        self.assertEqual(count, 2)
        self.assertIn('class="positive"', markup)
        self.assertIn('class="negative"', markup)
        self.assertIn("--bar-width:100.00%", markup)

    def test_bar_comparison_rejects_mixed_units_and_invalid_values(self):
        design = normalize_slide_design({
            "layout_type": "bar_comparison",
            "title": "不同口徑不可比較",
            "visual_elements": {"bars": [
                {"label": "BTC", "value": 100, "unit": "USD", "period": "同一週"},
                {"label": "ETH", "value": 10, "unit": "%", "period": "同一週"},
            ]},
        })
        self.assertEqual(design["layout_type"], "quote_impact")
        self.assertEqual(design["layout"], "impact_quote")

    def test_bar_comparison_supports_numeric_suffixes_without_losing_display_value(self):
        design = normalize_slide_design({
            "layout_type": "bar_comparison",
            "visual_elements": {"bars": [
                {"label": "BTC 淨流入", "value": "1.2M", "unit": "USD", "period": "同一日"},
                {"label": "ETH 淨流入", "value": "850K", "unit": "USD", "period": "同一日"},
            ]},
        })
        bars = design["visual_elements"]["bars"]
        self.assertEqual(bars[0]["numeric_value"], 1_200_000)
        self.assertEqual(bars[1]["numeric_value"], 850_000)
        markup, count = build_bar_comparison_markup(design["visual_elements"], [])
        self.assertEqual(count, 2)
        self.assertIn("1.2M", markup)

    def test_metric_spotlight_without_context_has_correct_reveal_count(self):
        design = normalize_slide_design({
            "layout_type": "metric_spotlight",
            "visual_elements": {"label": "BTC 價格", "value": "US$90,000"},
        })
        _, count = build_metric_spotlight_markup(design["visual_elements"], [])
        self.assertEqual(count, 1)

    def test_bar_comparison_rejects_different_reporting_periods(self):
        design = normalize_slide_design({
            "layout_type": "bar_comparison",
            "title": "不同期間不可直接比較",
            "visual_elements": {"bars": [
                {"label": "BTC", "value": 10, "unit": "%", "period": "本週"},
                {"label": "ETH", "value": 5, "unit": "%", "period": "本月"},
            ]},
        })
        self.assertEqual(design["layout_type"], "quote_impact")

    def test_metric_spotlight_emphasizes_primary_value_and_period(self):
        design = normalize_slide_design({
            "layout_type": "metric_spotlight",
            "visual_elements": {
                "label": "BTC 現貨 ETF 淨流入", "value": "US$420M", "period": "單日",
                "comparison_label": "前一交易日", "comparison_value": "US$180M",
                "context": "資金流入明顯增加",
            },
        })
        markup, count = build_metric_spotlight_markup(design["visual_elements"], ["420"])
        self.assertEqual(design["layout"], "metric_spotlight")
        self.assertEqual(count, 3)
        self.assertIn("metric-spotlight-value", markup)
        self.assertIn('US$<mark class="news-marker">420</mark>M', markup)
        self.assertIn("前一交易日", markup)

    def test_new_editorial_layouts_have_distinct_render_paths(self):
        from media import slide_renderer
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn('elif layout == "timeline_visual"', source)
        self.assertIn('elif layout == "bar_comparison"', source)
        self.assertIn('elif layout == "metric_spotlight"', source)
        self.assertIn('"timeline_visual", "bar_comparison", "metric_spotlight"', source)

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

    def test_animated_slide_css_escapes_braces_inside_python_f_string(self):
        from media import slide_renderer
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn(".metric-cards-layout .reveal-node.is-dimmed{{display:flex", source)
        self.assertIn(".metric-cards-layout .reveal-node.is-active{{display:flex", source)
        self.assertIn(".news-highlight-layout .reveal-node.is-dimmed{{display:block", source)
        self.assertIn(".news-highlight-layout .reveal-node.is-active{{display:block", source)

    def test_process_flow_css_supports_four_nodes_without_clipping(self):
        from media.slide_design import SLIDE_DESIGN_CSS
        self.assertIn(".process-flow-layout", SLIDE_DESIGN_CSS)
        self.assertIn("min-width:0", SLIDE_DESIGN_CSS)
        self.assertIn("overflow-wrap:anywhere", SLIDE_DESIGN_CSS)

    def test_process_flow_supports_four_nodes_and_staged_reveal(self):
        design = normalize_slide_design({
            "layout": "process_flow",
            "title": "資金傳導流程",
            "highlight_keywords": ["交易所"],
            "visual_elements": {"steps": [
                {"label": "第一步", "detail": "資金進入交易所"},
                {"label": "第二步", "detail": "交易所轉入鏈上錢包"},
                {"label": "第三步", "detail": "鏈上地址進行質押"},
                {"label": "第四步", "detail": "驗證者取得獎勵"},
                {"label": "超出上限", "detail": "不應出現"},
            ]},
        })
        self.assertEqual(design["layout"], "process_flow")
        markup, count = build_process_flow_markup(
            design["visual_elements"], design["highlight_keywords"]
        )
        self.assertEqual(count, 4)
        self.assertEqual(markup.count('class="process-flow-node reveal-node"'), 4)
        self.assertEqual(markup.count('class="process-flow-arrow reveal-node"'), 3)
        self.assertIn('class="news-marker"', markup)
        self.assertNotIn("超出上限", markup)

    def test_process_flow_can_parse_ordered_body_when_structured_steps_are_missing(self):
        design = normalize_slide_design({
            "layout": "process_flow",
            "title": "資金傳導流程",
            "body": "第一步：資金進入交易所；第二步：轉入鏈上錢包；最後：進行質押",
        })
        self.assertEqual(design["layout"], "process_flow")
        self.assertEqual(len(design["visual_elements"]["steps"]), 3)

    def test_process_flow_escapes_html_and_falls_back_without_two_steps(self):
        design = normalize_slide_design({
            "layout": "process_flow",
            "title": "<script>流程</script>",
            "visual_elements": {"steps": [
                {"label": "<script>攻擊</script>", "detail": "第一步"},
                {"label": "第二步", "detail": "第二步"},
            ]},
        })
        markup, count = build_process_flow_markup(design["visual_elements"], [])
        self.assertEqual(count, 2)
        self.assertIn("&lt;script&gt;", markup)
        self.assertNotIn("<script>", markup)
        fallback = normalize_slide_design({
            "layout": "process_flow", "title": "只有一個步驟",
            "visual_elements": {"steps": [{"label": "唯一步驟", "detail": "尚無下一步"}]},
        })
        self.assertEqual(fallback["layout_type"], "quote_impact")

    def test_daily_layout_uses_process_flow_for_ordered_explanations(self):
        from presentation import assign_daily_layout
        self.assertEqual(
            assign_daily_layout({"title": "資金流動流程", "body": "第一步進入交易所，第二步轉入鏈上錢包"}),
            "process_flow",
        )
        self.assertEqual(
            assign_daily_layout({"layout": "timeline", "title": "歷史時間線", "body": "2020年事件"}),
            "timeline",
        )

    def test_metric_cards_are_bounded_to_three_and_revealed_individually(self):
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
        self.assertEqual(count, 3)
        self.assertEqual(markup.count('class="metric-card reveal-node"'), 3)
        self.assertNotIn("不應出現", markup)
        self.assertNotIn("情緒", markup)

    def test_metric_card_active_reveal_does_not_expand_past_content_bounds(self):
        from media import slide_renderer
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn(
            ".metric-cards-layout .reveal-node.is-active{{display:flex!important;"
            "opacity:1!important;visibility:visible!important;transform:none!important;",
            source,
        )
        self.assertNotIn(
            ".metric-cards-layout .reveal-node.is-active{{display:flex!important;"
            "opacity:1!important;visibility:visible!important;transform:scale(1.02)",
            source,
        )
        self.assertIn("box-shadow:0 16px 42px", source)

    def test_metric_cards_require_at_least_two_valid_cards(self):
        markup, count = build_metric_cards_markup(
            {"cards": [{"label": "BTC", "value": "$90,000"}]}, []
        )
        self.assertEqual(markup, "")
        self.assertEqual(count, 0)

    def test_parent_content_rounding_tolerance_does_not_relax_card_overflow(self):
        from media import slide_renderer
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("const contentRoundingTolerancePx = 4;", source)
        self.assertIn(
            "content.scrollHeight > content.clientHeight + contentRoundingTolerancePx",
            source,
        )
        self.assertIn("item.scrollHeight > item.clientHeight + 1", source)
        self.assertIn("rect.bottom > frameBox.bottom - 12", source)


if __name__ == "__main__":
    unittest.main()
