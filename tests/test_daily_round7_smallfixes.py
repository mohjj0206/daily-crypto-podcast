"""Daily 第七輪小修清單（工人 E）測試：字級、浮水印、標題語意、

Research Assist 預算、結尾語音 CTA、audit 計數對齊。
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ass_text(font_size):
    return (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n"
        "PlayResX: 1920\nPlayResY: 1080\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,Noto Sans CJK TC,{font_size},&H00FFFFFF,&H000000FF,"
        "&H00000000,&H99000000,0,0,0,0,100,100,0,0,1,3,0,2,315,315,60,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.00,0:00:05.00,Default,,0,0,0,,"
        "{\\q2}{\\an2\\pos(960,1062)}比特幣洗掉一百億美元\n"
    )


def _style_font_size(path):
    for line in open(path, encoding="utf-8"):
        if line.startswith("Style:"):
            return int(line.split(",")[2])
    raise AssertionError("no Style line")


class BurnedSubtitleFontFloorTests(unittest.TestCase):
    def test_scale_floors_at_72_so_ink_height_reaches_42px(self):
        from media.avatar_compositor import _scale_ass_font_sizes

        with tempfile.TemporaryDirectory() as directory:
            # Daily 主片舊路徑：名義 66 × 0.80 = 53，墨高實測 33px。
            path = os.path.join(directory, "subs.ass")
            open(path, "w", encoding="utf-8").write(_ass_text(66))
            _scale_ass_font_sizes(path, 0.80)
            self.assertEqual(_style_font_size(path), 72)
            # Shorts 舊路徑：68 × 0.88 = 60，同樣墊高。
            open(path, "w", encoding="utf-8").write(_ass_text(68))
            _scale_ass_font_sizes(path, 0.88)
            self.assertEqual(_style_font_size(path), 72)
            # 本來就大的字級照常縮放，不被下限放大。
            open(path, "w", encoding="utf-8").write(_ass_text(120))
            _scale_ass_font_sizes(path, 0.80)
            self.assertEqual(_style_font_size(path), 96)

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
    def test_rendered_subtitle_ink_height_at_least_42px(self):
        from media.avatar_compositor import _scale_ass_font_sizes

        with tempfile.TemporaryDirectory() as directory:
            ass_path = os.path.join(directory, "subs.ass")
            png_path = os.path.join(directory, "frame.png")
            open(ass_path, "w", encoding="utf-8").write(_ass_text(66))
            _scale_ass_font_sizes(ass_path, 0.80)
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                 "color=c=black:s=1920x1080:d=1",
                 "-vf", f"ass={ass_path}", "-frames:v", "1", png_path],
                check=True,
            )
            from PIL import Image
            import numpy as np

            image = np.asarray(Image.open(png_path).convert("L"), dtype=int)
            rows = np.where((image > 200).sum(axis=1) > 5)[0]
            ink_height = int(rows.max() - rows.min() + 1)
            self.assertGreaterEqual(ink_height, 42, f"墨高 {ink_height}px")

    def test_badge_font_size_is_46px_in_episode_tsx(self):
        source = open(
            os.path.join(ROOT, "revideo_engine/src/scenes/episode.tsx"),
            encoding="utf-8",
        ).read()
        self.assertIn("const BADGE_FONT_PX = 46;", source)
        self.assertEqual(source.count("fontSize={BADGE_FONT_PX}"), 2)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
class IntroWatermarkTests(unittest.TestCase):
    def test_info_mp4_has_no_klingai_watermark_pixels(self):
        info = os.path.join(ROOT, "info.mp4")
        with tempfile.TemporaryDirectory() as directory:
            frame = os.path.join(directory, "frame.png")
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", "2.5", "-i", info,
                 "-frames:v", "1", frame],
                check=True,
            )
            from PIL import Image
            import numpy as np

            image = np.asarray(Image.open(frame).convert("L"), dtype=int)
            self.assertEqual(image.shape, (720, 1280))
            # 原浮水印區 x1124–1250、y674–697：舊檔最大亮度 255。
            zone = image[666:710, 1105:1270]
            self.assertLess(int(zone.max()), 60)

    def test_info_mp4_specs_unchanged(self):
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "stream=codec_type,width,height,r_frame_rate",
             "-show_entries", "format=duration", "-of", "json",
             os.path.join(ROOT, "info.mp4")],
            check=True, capture_output=True, text=True,
        )
        data = json.loads(probe.stdout)
        video = [s for s in data["streams"] if s["codec_type"] == "video"][0]
        self.assertEqual((video["width"], video["height"]), (1280, 720))
        self.assertEqual(video["r_frame_rate"], "24/1")
        self.assertAlmostEqual(float(data["format"]["duration"]), 5.041667, places=3)
        self.assertTrue(any(s["codec_type"] == "audio" for s in data["streams"]))


class TitleSemanticConsistencyTests(unittest.TestCase):
    def test_modifier_difference_passes(self):
        from script_writer import check_title_content_consistency

        # 第六輪實例：口播「洗掉超過一百億」vs 標題「槓桿洗掉一百億」。
        script = (
            "女：比特幣站回47,995美元。第四季多單被洗掉超過一百億美元，"
            "槓桿出清的速度比想像中快，華府同時送出流動性。"
        )
        result = check_title_content_consistency(
            "槓桿洗掉一百億美元！比特幣47,995美元，華府送流動性", script,
        )
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["publish_blocked"])

    def test_unrelated_title_still_blocked(self):
        from script_writer import check_title_content_consistency

        script = "女：今天聊比特幣價格與ETF資金流向，市場橫盤震盪。"
        result = check_title_content_consistency(
            "量子電腦威脅比特幣安全", script,
        )
        self.assertTrue(result["publish_blocked"], result)

    def test_opposite_direction_title_still_blocked(self):
        from script_writer import check_title_content_consistency

        script = "女：比特幣暴跌創新低，槓桿多單連環爆倉，市場恐慌蔓延。"
        result = check_title_content_consistency(
            "比特幣暴漲創新高", script,
        )
        self.assertTrue(result["publish_blocked"], result)


class ResearchAssistBudgetTests(unittest.TestCase):
    def test_slow_gemini_fallback_is_skipped_within_budget(self):
        import scripts.production_research as research

        def slow_gemini(*args, **kwargs):
            time.sleep(3)
            return "{}"

        with tempfile.TemporaryDirectory() as directory:
            cwd = os.getcwd()
            os.chdir(directory)
            try:
                with mock.patch.object(
                    research, "_sync_notebook",
                    return_value={"status": "skipped", "source_ids": []},
                ), mock.patch.object(
                    research, "call_gemini", side_effect=slow_gemini,
                ), mock.patch.dict(
                    os.environ, {"RESEARCH_ASSIST_GEMINI_BUDGET_SECONDS": "0.2"},
                ):
                    started = time.monotonic()
                    report = research.run_research_assist(
                        "daily", "測試主題", "來源文字 https://example.com/a",
                    )
                    elapsed = time.monotonic() - started
            finally:
                os.chdir(cwd)
        self.assertLess(elapsed, 2.0, f"耗時 {elapsed:.2f}s，未快速跳過")
        self.assertEqual(report["status"], "degraded")
        self.assertIn("超過總預算", report["research_error"])
        self.assertEqual(
            report["research_budget"]["gemini_fallback_budget_seconds"], 0.2,
        )

    def test_fast_gemini_fallback_still_used(self):
        import scripts.production_research as research

        with tempfile.TemporaryDirectory() as directory:
            cwd = os.getcwd()
            os.chdir(directory)
            try:
                with mock.patch.object(
                    research, "_sync_notebook",
                    return_value={"status": "skipped", "source_ids": []},
                ), mock.patch.object(
                    research, "call_gemini",
                    return_value=json.dumps({"core_question": "測試？"}),
                ):
                    report = research.run_research_assist(
                        "daily", "測試主題", "來源文字",
                    )
            finally:
                os.chdir(cwd)
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["research"]["core_question"], "測試？")


class VoiceSubscribeCtaTests(unittest.TestCase):
    def test_existing_signoff_gets_voice_cta_before_farewell(self):
        from media.branding import ensure_voice_subscribe_cta

        dialogues = [
            ("女", "今天的分析就到這裡，感謝你的收看。"),
            ("男", "我們下次見！"),
        ]
        result = ensure_voice_subscribe_cta(dialogues)
        joined = "".join(text for _, text in result)
        self.assertIn("按讚、訂閱", joined)
        self.assertIn("小鈴鐺", joined)
        self.assertTrue(result[-1][1].endswith("我們下次見！"))
        self.assertLess(joined.index("訂閱"), joined.index("下次見"))

    def test_no_signoff_gets_closing_cta_and_farewell(self):
        from media.branding import ensure_voice_subscribe_cta

        result = ensure_voice_subscribe_cta([("女", "比特幣站回四萬七。")])
        joined = "".join(text for _, text in result)
        self.assertIn("感謝你的收看", joined)
        self.assertIn("按讚、訂閱", joined)
        self.assertEqual(result[-1], ("男", "我們下次見！"))

    def test_existing_cta_not_duplicated(self):
        from media.branding import ensure_voice_subscribe_cta

        dialogues = [("男", "記得訂閱《幣看深潛》，我們下次見！")]
        self.assertEqual(ensure_voice_subscribe_cta(dialogues), dialogues)

    def test_laomo_follows_skips_cta_and_farewell(self):
        # 老莫接續時交棒句後直接老莫：不插入訂閱 CTA、不補下次見
        # （2026-12-16 晚間日報 v1 老莫前 CTA 硬傷）。
        from media.branding import ensure_voice_subscribe_cta

        dialogues = [
            ("女", "兩邊證據都有，所以這個問題我們不自己下結論。"),
            ("男", "交給老莫。他看盤不看喊話。"),
        ]
        self.assertEqual(
            ensure_voice_subscribe_cta(dialogues, laomo_follows=True),
            dialogues)

    def test_daily_main_renderer_wires_voice_cta(self):
        source = open(
            os.path.join(ROOT, "media/main_renderer.py"), encoding="utf-8",
        ).read()
        self.assertIn("laomo_follows=bool(sdata.get(\"laomo_segment\"))", source)


class AuditCountingTests(unittest.TestCase):
    def test_advisory_count_matches_warnings_list(self):
        from scripts.orchestrator import update_production_qa_report

        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            manifest_path = os.path.join(directory, "manifest.json")
            with open(manifest_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "pipeline": "daily_main",
                    "output_validation": {"main": {"status": "passed"}},
                    "visual_timeline_summary": {"warning_count": 1},
                    "subtitle_timeline_summary": {"warning_count": 2},
                    "visual_quality_summary": {"status": "warning"},
                    "narration_visual_alignment": {
                        "warning_count": 3,
                        "warnings": [{"code": "a", "message": "甲"}],
                    },
                }, handle)
            report = update_production_qa_report(
                manifest_path, output_path=report_path,
                integrity_path=os.path.join(directory, "missing.json"),
            )
        self.assertEqual(report["advisory_warning_count"], 7)
        self.assertEqual(
            report["advisory_warning_count"],
            sum(item.get("count", 1) for item in report["warnings"]),
        )
        # 每個計數來源都有條目，不再出現 7 vs 5。
        self.assertGreaterEqual(len(report["warnings"]), 5)

    def test_cross_scene_summary_excludes_smoke_duplicates(self):
        from media.slide_layout_telemetry import append_stage_layout_summary

        rows = [
            # smoke 場景（先跑，slide 編號與正片重複）
            {"slide": 2, "renderer": "revideo", "elements": [{"x": 1}]},
            {"slide": 3, "renderer": "revideo", "elements": [{"x": 1}]},
            # 正片（後跑，同編號的最後一筆）
            {"slide": 1, "renderer": "revideo", "elements": [{"x": 1}, {"x": 2}]},
            {"slide": 2, "renderer": "revideo", "elements": [{"x": 1}, {"x": 2}]},
            {"slide": 3, "renderer": "revideo", "elements": [{"x": 1}]},
        ]
        with tempfile.TemporaryDirectory() as directory:
            timings = os.path.join(directory, "timings.jsonl")
            with open(timings, "w", encoding="utf-8") as handle:
                for row in rows:
                    handle.write(json.dumps(
                        {"stage": "slide_text_layout", "details": row},
                    ) + "\n")
            cwd = os.getcwd()
            os.chdir(directory)
            try:
                with mock.patch.dict(
                    os.environ, {"PRODUCTION_STAGE_TIMINGS": timings},
                ):
                    summary = append_stage_layout_summary()
            finally:
                os.chdir(cwd)
        self.assertEqual(summary["slide_count"], 3)
        self.assertEqual(summary["excluded_duplicate_row_count"], 2)
        self.assertEqual(summary["text_element_count"], 5)

    def test_layout_summary_footnote_not_stale(self):
        source = open(
            os.path.join(ROOT, "media/main_renderer.py"), encoding="utf-8",
        ).read()
        self.assertNotIn("26–34px", source)


if __name__ == "__main__":
    unittest.main()
