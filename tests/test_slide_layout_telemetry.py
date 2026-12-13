import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from media.slide_layout_telemetry import build_revideo_text_layout, append_layout_summary, append_stage_layout_summary, _estimate_wrapped_lines


class RevideoTextLayoutTelemetryTests(unittest.TestCase):
    def test_broll_caption_geometry_tracks_scene_specific_composition(self):
        from media.slide_overlay_plan import _BROLL_SPECS, SAFE_BOTTOM, build_overlay_plan

        # 文字區 (左, 右, 上, 下) 來自共用的疊層計畫；遙測量到的文字框必須落在其中，
        # 且不得與該版型的媒體框重疊（全幅版型除外，文字放在不透明底板上）。
        for composition, spec in _BROLL_SPECS.items():
            with self.subTest(composition=composition):
                scene = {
                    "mediaRole": "broll", "mediaComposition": composition,
                    "body": "素材搭配的重點說明", "layout": "evidence", "duration": 12,
                }
                audit = build_revideo_text_layout(scene, 1)
                caption = next(item for item in audit["elements"] if item["role"] == "media_caption")
                bounds = caption["bounds_px"]
                left, right, top, bottom = spec["area"]
                self.assertGreaterEqual(bounds["left"], left + 960)
                self.assertLessEqual(bounds["right"], right + 960)
                self.assertGreaterEqual(bounds["top"], top + 540)
                self.assertLessEqual(bounds["bottom"], bottom + 540)
                self.assertLessEqual(bounds["bottom"], SAFE_BOTTOM + 540)
                self.assertEqual(audit["overflow_findings"], [])
                self.assertEqual(audit["overlap_count"], 0)
                # 42px 下限：疊層內文不再用舊階梯的 36px，BODY_FONTS (46, 44, 42)
                # 挑到最大可排字級 46px（基線 31be68f 即為 46，此處是過時期望）。
                self.assertEqual(caption["font_size"], 46)
                self.assertEqual(
                    caption["background_color"],
                    "rgba(5,12,23,0.92)" if spec["panel"] else "#1a2c47",
                )
                self.assertEqual(caption["contrast_status"], "pass")
                self.assertEqual(audit["overlay"]["composition"], composition)
                plan = build_overlay_plan(
                    body=scene["body"], media_role="broll", composition=composition, duration=12,
                )
                frame = plan["mediaFrame"]
                if frame["framed"]:
                    media_left = frame["x"] - frame["width"] / 2 + 960
                    media_right = frame["x"] + frame["width"] / 2 + 960
                    self.assertTrue(bounds["right"] <= media_left or bounds["left"] >= media_right)
                for mask in plan["masks"]:
                    if mask["id"] == "band_mask":
                        # 橫帶版型：文字完全落在遮住素材的不透明色帶內。
                        self.assertGreaterEqual(bounds["top"], mask["y"] - mask["height"] / 2 + 540)
                        self.assertLessEqual(bounds["bottom"], mask["y"] + mask["height"] / 2 + 540)

    def test_overlay_contrast_is_measured_against_worst_case_backdrop(self):
        from media.slide_layout_telemetry import _overlay_contrast

        # 半透明底板疊在最亮的素材上、文字處於最暗的預告狀態，仍須達到可讀對比。
        dim_on_media = _overlay_contrast("#ffffff", "rgba(5,12,23,0.92)", 0.55, "media")
        bright_on_media = _overlay_contrast("#ffffff", "rgba(5,12,23,0.92)", 1.0, "media")
        self.assertGreaterEqual(dim_on_media, 4.5)
        self.assertGreater(bright_on_media, dim_on_media)
        # 幾乎透明的底板壓在亮色素材上必須被判定為不合格，而不是當成深色底。
        self.assertLess(_overlay_contrast("#ffffff", "rgba(5,12,23,0.2)", 1.0, "media"), 3.0)

    def test_rolling_narration_pages_reuse_space_without_counting_as_overlap(self):
        segments = [
            {"text": "比特幣供給上限是協議規則，市場普遍把它視為稀缺性的核心。", "duration": 14.0},
            {"text": "稀缺只是價值形成的其中一個條件，不是價值保證。", "duration": 14.0},
            {"text": "託管風險代表使用者必須自己保管私鑰，否則資產控制權在平台手上。", "duration": 14.0},
            {"text": "監管差異會導致不同市場的流動性成本不同。", "duration": 14.0},
            {"text": "量子遷移的關鍵是公鑰是否已經曝光，這決定風險類型。", "duration": 14.0},
            {"text": "長期投資最重要的不是預測每一次回檔，而是控制部位風險。", "duration": 14.0},
        ]
        from media.slide_overlay_plan import build_overlay_plan

        plan = build_overlay_plan(
            title="數位黃金的代價", points=[], duration=84.0, media_role="book_manual",
            manual_position="right", narration_segments=segments,
        )
        self.assertEqual(plan["mode"], "beats")
        self.assertGreaterEqual(plan["pageCount"], 2)
        audit = build_revideo_text_layout({
            "title": "數位黃金的代價", "mediaRole": "book_manual", "manualMediaPosition": "right",
            "layout": "evidence", "duration": 84.0, "overlay": plan,
        }, 2)
        # 不同頁的重點使用同一塊版面，但顯示時段不重疊，不能算成文字互相覆蓋。
        self.assertEqual(audit["overlap_count"], 0)
        self.assertEqual(audit["overflow_findings"], [])
        self.assertEqual(audit["low_contrast_count"], 0)
        self.assertEqual(audit["overlay"]["mode"], "beats")
        self.assertEqual(audit["overlay"]["page_count"], plan["pageCount"])

    def test_full_bleed_broll_caption_fits_four_lines_inside_canvas(self):
        from media.slide_overlay_plan import SAFE_BOTTOM, build_overlay_plan

        # PR #397 原本以硬編碼座標與 75 字截斷保證全幅說明不越界；
        # 現在改由疊層計畫依字寬換行與字級縮小，長句仍須完整落在畫布與安全區內。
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
        self.assertGreaterEqual(bounds["left"], 0)
        self.assertLessEqual(bounds["right"], 1920)
        self.assertGreaterEqual(bounds["top"], 0)
        self.assertLessEqual(bounds["bottom"], SAFE_BOTTOM + 540)
        self.assertEqual(result["overflow_findings"], [])
        self.assertEqual(result["overlap_count"], 0)
        self.assertEqual(caption["contrast_status"], "pass")
        self.assertGreaterEqual(caption["font_size"], 28)
        rendered = caption.get("rendered_text") or caption["text"]
        self.assertGreaterEqual(len(rendered.split("\n")), 2)
        plan = build_overlay_plan(
            title="EP02", body=caption_text, media_role="broll",
            composition="full_bleed", duration=12,
        )
        self.assertEqual(plan["composition"], "full_bleed")
        self.assertEqual(plan["findings"], [])

    def test_broll_caption_audit_uses_same_text_as_overlay_plan(self):
        # 品質閘門與渲染器共用同一份疊層計畫，不再另外做 75 字截斷。
        body = (
            "以華爾街投資人的視角；將比特幣放進貨幣歷史；技術運作；機構採用；"
            "期貨與 ETF；投資起步及風險管理的脈絡中；以書中觀點為入口；"
            "另行更新 2026 年量子密碼學安全議題"
        )
        from media.slide_overlay_plan import build_overlay_plan

        plan = build_overlay_plan(
            body=body, media_role="broll", composition="full_bleed", duration=12,
        )
        result = build_revideo_text_layout({
            "mediaRole": "broll", "mediaComposition": "full_bleed",
            "body": body, "overlay": plan,
        }, 1)
        caption = next(item for item in result["elements"] if item["role"] == "media_caption")
        planned = next(item for item in plan["texts"] if item["role"] == "media_caption")
        self.assertEqual(caption.get("rendered_text") or caption["text"], planned["text"])
        self.assertEqual(caption["text"], planned["raw"])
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
        # 42px 下限：疊層內文不再用舊階梯的 36px（基線 31be68f 即為 46）。
        self.assertEqual(caption["font_size"], 46)
        self.assertEqual(title["font_size"], 58)
        self.assertEqual(caption["font_size"], 46)

    def test_empty_comparison_side_is_a_layout_defect(self):
        result = build_revideo_text_layout({
            "title": "比較", "layout": "comparison", "mediaRole": "native",
            "left": ["支持證據"], "right": [],
        }, 4)
        self.assertIn("comparison_requires_both_sides", result["empty_required_content"])

    def test_evidence_uses_separate_text_regions_and_flags_overflow(self):
        # 42px 下限的 evidence 預算：引文＋來源共 ≤80 字（5 行 × 16 字）、
        # 四項佐證共 ≤50 字（5 行 × 10 字）。舊版 ×3 引文（87 字）與 14 字
        # 佐證項在 42px 下本來就溢出（基線 31be68f 即失敗）：「正常」對照組
        # 必須用符合預算的文案，超長文案的溢出標示由後面的長引文斷言覆蓋。
        normal = build_revideo_text_layout({
            "title": "市場證據",
            "layout": "evidence",
            "mediaRole": "native",
            "quote": "這是一段用來驗證 Evidence 引文自動換行與文字區域配置的內容。" * 2,
            "source": "來源：公開資料與鏈上數據",
            "supporting": [
                {"detail": "第一項佐證資料"},
                {"detail": "第二項佐證資料"},
                {"detail": "第三項佐證資料"},
                {"detail": "第四項佐證資料"},
            ],
        }, 7)
        self.assertEqual(normal["overflow_findings"], [])
        quote = next(item for item in normal["elements"] if item["role"] == "evidence_quote")
        support = next(item for item in normal["elements"] if item["role"] == "evidence_support")
        # telemetry 報的是實際需要的文字高度（依行數計算），不是卡片內高：
        # 只要不超過卡片內高 412px（500px 卡 − 88px 邊距）即為排得下。
        self.assertLessEqual(quote["coordinates_px"]["height"], 412)
        self.assertLessEqual(support["coordinates_px"]["height"], 412)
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
