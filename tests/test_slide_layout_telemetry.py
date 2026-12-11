import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from media.slide_layout_telemetry import build_revideo_text_layout, append_layout_summary, append_stage_layout_summary, _estimate_wrapped_lines


class RevideoTextLayoutTelemetryTests(unittest.TestCase):
    def test_broll_caption_geometry_tracks_scene_specific_composition(self):
        expected = {
            "split_left": (560, 45, 650, 360),
            "split_right": (-560, 45, 650, 360),
            "top_band": (0, 220, 1500, 170),
            "lower_band": (0, 220, 1500, 150),
            "inset": (-540, 40, 650, 360),
            "full_bleed": (-300, 175, 1040, 240),
        }
        for composition, (x, y, width, height) in expected.items():
            with self.subTest(composition=composition):
                audit = build_revideo_text_layout({
                    "mediaRole": "broll", "mediaComposition": composition,
                    "body": "素材搭配的重點說明", "layout": "evidence",
                }, 1)
                caption = next(item for item in audit["elements"] if item["role"] == "media_caption")
                self.assertEqual(caption["coordinates_px"]["x"], x + 960)
                self.assertEqual(caption["coordinates_px"]["y"], y + 540)
                self.assertEqual(caption["coordinates_px"]["width"], width)
                self.assertEqual(caption["coordinates_px"]["height"], height)
                self.assertNotIn("broll_caption_subtitle_safe_zone_overlap", audit["overflow_findings"])
                self.assertEqual(caption["font_size"], 36)
                self.assertEqual(caption["background_color"], "rgba(5,12,23,0.97)")
                self.assertEqual(caption["contrast_status"], "pass")

    def test_full_bleed_broll_caption_fits_four_lines_inside_canvas(self):
        caption_text = (
            "以華爾街投資人的視角；將比特幣放進貨幣歷史；技術運作；"
            "機構採用；期貨與 ETF；投資起步及風險管理的脈絡中；"
            "以書中觀點為入口；另行更新 2026 年量子密碼學安全議題"
        )
        result = build_revideo_text_layout({
            "title": "EP02",
            "layout": "timeline_steps",
            "mediaRole": "broll",
            "mediaComposition": "full_bleed",
            "body": caption_text,
        }, 1)
        caption = next(item for item in result["elements"] if item["role"] == "media_caption")
        bounds = caption["bounds_px"]
        self.assertEqual(caption["coordinates_px"]["x"], 660)
        self.assertEqual(caption["coordinates_px"]["height"], 240)
        self.assertGreaterEqual(bounds["left"], 0)
        self.assertLessEqual(bounds["right"], 1920)
        self.assertLessEqual(bounds["bottom"], 864)
        self.assertEqual(_estimate_wrapped_lines(caption_text, 970, 36), 4)
        self.assertEqual(result["overflow_findings"], [])
        self.assertEqual(len(caption["text"]), 75)

    def test_broll_caption_audit_uses_same_truncated_copy_as_renderer(self):
        result = build_revideo_text_layout({
            "mediaRole": "broll", "mediaComposition": "full_bleed",
            "body": "以華爾街投資人的視角；將比特幣放進貨幣歷史；技術運作；機構採用；期貨與 ETF；投資起步及風險管理的脈絡中；以書中觀點為入口；另行更新 2026 年量子密碼學安全議題",
        }, 1)
        caption = next(item for item in result["elements"] if item["role"] == "media_caption")
        self.assertEqual(caption["text"], caption["text"][:75])
        self.assertGreaterEqual(caption["bounds_px"]["left"], 0)
        self.assertLessEqual(caption["bounds_px"]["right"], 1920)
        self.assertLessEqual(caption["bounds_px"]["bottom"], 864)
        self.assertEqual(result["overflow_findings"], [])

    def test_records_each_text_element_style_color_coordinates_and_contrast(self):
        scene = {
            "title": "穩定幣支付鏈",
            "layout": "comparison",
            "mediaRole": "native",
            "leftTitle": "Arc",
            "left": ["交易量 1.8B", "用戶留存待觀察"],
            "rightTitle": "Tempo",
            "right": ["交易量 1.0B", "仍需驗證"],
        }
        result = build_revideo_text_layout(scene, 3)
        self.assertEqual(result["element_count"], 4)
        self.assertIn("VS", [item["text"] for item in result["elements"]])
        title = next(item for item in result["elements"] if item["role"] == "title")
        self.assertEqual(title["text_color"], "#fff4d6")
        self.assertEqual(title["text_align"], "left")
        self.assertIn("font_size", title)
        self.assertIn("coordinates_px", title)
        self.assertIn("bounds_normalized", title)
        self.assertIsNotNone(title["contrast_ratio"])
        self.assertTrue(all(item["background_color"] for item in result["elements"]))

    def test_media_titles_and_full_bleed_captions_use_declared_high_contrast_panels(self):
        result = build_revideo_text_layout({
            "title": "鏈上支付", "layout": "evidence", "mediaRole": "broll",
            "body": "觀察實際支付使用情況",
        }, 1)
        title = next(item for item in result["elements"] if item["role"] == "title")
        caption = next(item for item in result["elements"] if item["role"] == "media_caption")
        self.assertEqual(title["contrast_status"], "pass")
        self.assertEqual(caption["contrast_status"], "pass")
        self.assertEqual(result["unknown_contrast_count"], 0)
        self.assertEqual(title["font_size"], 58)
        self.assertEqual(caption["font_size"], 36)
        self.assertEqual(title["font_size"], 58)
        self.assertEqual(caption["font_size"], 36)

    def test_empty_comparison_side_is_a_layout_defect(self):
        result = build_revideo_text_layout({
            "title": "比較", "layout": "comparison", "mediaRole": "native",
            "left": ["支持證據"], "right": [],
        }, 4)
        self.assertIn("comparison_requires_both_sides", result["empty_required_content"])

    def test_evidence_uses_separate_text_regions_and_flags_overflow(self):
        normal = build_revideo_text_layout({
            "title": "市場證據",
            "layout": "evidence",
            "mediaRole": "native",
            "quote": "這是一段用來驗證 Evidence 引文自動換行與文字區域配置的內容。" * 3,
            "source": "來源：公開資料與鏈上數據",
            "supporting": [
                {"detail": "第一項可以獨立核對的佐證資料"},
                {"detail": "第二項可以獨立核對的佐證資料"},
                {"detail": "第三項可以獨立核對的佐證資料"},
                {"detail": "第四項可以獨立核對的佐證資料"},
            ],
        }, 7)
        self.assertEqual(normal["overflow_findings"], [])
        quote = next(item for item in normal["elements"] if item["role"] == "evidence_quote")
        support = next(item for item in normal["elements"] if item["role"] == "evidence_support")
        self.assertEqual(quote["coordinates_px"]["height"], 412)
        self.assertEqual(support["coordinates_px"]["height"], 412)
        self.assertLess(quote["bounds_px"]["right"], support["bounds_px"]["left"])

        self.assertGreater(_estimate_wrapped_lines("超長引文內容" * 500, 458, 19), 8)

    def test_cross_scene_summary_aggregates_layout_findings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "story_slide_layout_audit.jsonl"
            rows = [
                {"slide": 1, "text_layout": build_revideo_text_layout({
                    "title": "證據", "layout": "evidence", "mediaRole": "native",
                    "body": "資料說明", "supporting": [{"label": "來源"}],
                }, 1)},
                {"slide": 2, "text_layout": build_revideo_text_layout({
                    "title": "比較", "layout": "comparison", "mediaRole": "native",
                    "left": ["A"], "right": [],
                }, 2)},
            ]
            import json
            path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
            summary = append_layout_summary(str(path), rows[-1]["text_layout"])
            self.assertEqual(summary["slide_count"], 2)
            self.assertEqual(summary["empty_content_slide_count"], 1)
            self.assertEqual(summary["text_element_count"], 7)


    def test_stage_summary_aggregates_playwright_and_revideo_events(self):
        with tempfile.TemporaryDirectory() as directory:
            timings = Path(directory) / "production_stage_timings.jsonl"
            events = [
                {"stage": "slide_text_layout", "details": {
                    "slide": 1, "text_elements": [{"text": "標題"}],
                    "low_contrast_count": 1, "text_overlap_count": 0,
                }},
                {"stage": "slide_text_layout", "details": {
                    "slide": 2, "renderer": "revideo", "elements": [{"text": "內容"}],
                    "unknown_contrast_count": 1, "empty_required_content": ["empty"],
                }},
            ]
            import json
            timings.write_text("".join(json.dumps(item) + "\n" for item in events), encoding="utf-8")
            with patch.dict("os.environ", {"PRODUCTION_STAGE_TIMINGS": str(timings)}):
                summary = append_stage_layout_summary()
            self.assertEqual(summary["slide_count"], 2)
            self.assertEqual(summary["text_element_count"], 2)
            self.assertEqual(summary["low_contrast_count"], 1)
            self.assertEqual(summary["unknown_contrast_count"], 1)
            self.assertEqual(summary["empty_content_slide_count"], 1)


    def test_process_layout_logs_connector_glyph_as_a_text_element(self):
        result = build_revideo_text_layout({
            "title": "處理流程", "layout": "process_flow", "mediaRole": "native",
            "steps": [{"label": "收集", "detail": "資料"}, {"label": "驗證", "detail": "來源"}],
        }, 5)
        arrows = [item for item in result["elements"] if item["role"] == "process_arrow"]
        self.assertEqual(len(arrows), 1)
        self.assertEqual(arrows[0]["text"], "›")
        self.assertEqual(arrows[0]["text_color"], "#e7b65c")
        self.assertIn("line_height", arrows[0])
        self.assertIn("letter_spacing", arrows[0])


    def test_bar_comparison_is_logged_as_chart_not_as_empty_comparison_cards(self):
        result = build_revideo_text_layout({
            "title": "各公鏈穩定幣供應量",
            "layout": "bar_comparison",
            "mediaRole": "native",
            "chart": {"points": [
                {"label": "Ethereum", "value": 120, "display": "120B"},
                {"label": "Tron", "value": 75, "display": "75B"},
            ]},
        }, 6)
        self.assertEqual(result["empty_required_content"], [])
        self.assertEqual(result["element_count"], 3)
        self.assertEqual(
            [item["role"] for item in result["elements"]],
            ["title", "chart_label_value", "chart_label_value"],
        )


if __name__ == "__main__":
    unittest.main()
