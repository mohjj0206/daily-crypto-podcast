import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import subprocess

from scripts.visual_quality_2 import _ocr_review_frame

from scripts.visual_quality_2 import inspect_ass, export_review_frames


def _ass(events, *, width=1920, height=1080):
    return (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events)
    )


class VisualQuality2Tests(unittest.TestCase):
    def test_accepts_single_caption_inside_lower_safe_zone(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.ass"
            path.write_text(_ass([
                r"Dialogue: 0,0:00:01.00,0:00:02.00,Main,,0,0,0,,{\an2\pos(960,1026)}測試字幕"
            ]), encoding="utf-8")
            result = inspect_ass(path)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["event_count"], 1)

    def test_rejects_overlapping_caption_events(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.ass"
            path.write_text(_ass([
                r"Dialogue: 0,0:00:01.00,0:00:02.00,Main,,0,0,0,,{\pos(960,1026)}第一行",
                r"Dialogue: 0,0:00:01.50,0:00:02.50,Main,,0,0,0,,{\pos(960,1026)}第二行",
            ]), encoding="utf-8")
            result = inspect_ass(path)
        self.assertEqual(result["status"], "failed")
        self.assertIn("overlapping_subtitle_events", {item["code"] for item in result["errors"]})

    def test_rejects_subtitle_anchor_outside_safe_area(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.ass"
            path.write_text(_ass([
                r"Dialogue: 0,0:00:01.00,0:00:02.00,Main,,0,0,0,,{\pos(10,1075)}裁切字幕"
            ]), encoding="utf-8")
            result = inspect_ass(path)
        self.assertEqual(result["status"], "failed")
        codes = {item["code"] for item in result["errors"]}
        self.assertIn("subtitle_x_outside_safe_area", codes)
        self.assertIn("subtitle_y_outside_safe_area", codes)


    def test_shared_compositor_burns_subtitles_once_before_host_overlays(self):
        source = Path("media/avatar_compositor.py").read_text(encoding="utf-8")
        start = source.index('def mux_speaker_avatars(')
        end = source.index('\ndef mux_vertical_speaker_avatars(', start)
        compositor = source[start:end]
        self.assertEqual(compositor.count("ass='"), 1)
        self.assertIn("[0:v]{safe_video},ass=", compositor)
        self.assertIn("[v_sub][cat_idle_scaled]overlay", compositor)
        vertical_start = end
        vertical_end = source.index('\ndef mux_tutorial_avatars(', vertical_start)
        vertical = source[vertical_start:vertical_end]
        self.assertEqual(vertical.count("ass='"), 1)

    def test_all_main_video_workflows_run_visual_quality_and_upload_review_frames(self):
        workflows = {
            ".github/workflows/render.yml": ("daily_main.mp4", "subs.ass"),
            ".github/workflows/minimal_story.yml": ("story_main.mp4", "story_subs.ass"),
            ".github/workflows/special_topic.yml": ("tutorial_main.mp4", "tutorial_main.ass"),
        }
        for workflow, (video, subtitles) in workflows.items():
            source = Path(workflow).read_text(encoding="utf-8")
            self.assertIn("scripts.visual_quality_2", source, workflow)
            self.assertIn(video, source, workflow)
            self.assertIn(subtitles, source, workflow)
            self.assertIn("visual_quality_2_report.json", source, workflow)
            self.assertIn("visual_qa_frames/", source, workflow)

    def test_editorial_charts_have_readable_titles_date_sampling_and_volume_peak(self):
        source = Path("chart_maker.py").read_text(encoding="utf-8")
        self.assertIn("EDITORIAL_CHART_TITLE_FONT_SIZE = 26", source)
        self.assertIn("AutoDateLocator(minticks=4, maxticks=6)", source)
        self.assertIn("成交額峰值", source)
        self.assertIn("#FB7185", source)

    def test_brand_intro_animation_leaves_room_for_title_and_outro_hosts_are_larger(self):
        source = Path("media/branding.py").read_text(encoding="utf-8")
        self.assertIn("height * 0.55", source)
        self.assertIn("int(440 * scale)", source)
        self.assertIn("else 520 * scale", source)


    def test_rejects_caption_without_explicit_safe_position(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.ass"
            path.write_text(_ass([
                "Dialogue: 0,0:00:01.00,0:00:02.00,Main,,0,0,0,,沒有位置標記"
            ]), encoding="utf-8")
            result = inspect_ass(path)
        self.assertEqual(result["status"], "failed")
        self.assertIn("subtitle_position_missing", {item["code"] for item in result["errors"]})


    def test_all_shared_intro_callers_use_the_compositor_safe_band(self):
        for path in ("build_minimal_story.py", "build_special_topic.py", "media/tutorial_assets.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("title_y=690, subtitle_y=770", source, path)
            self.assertIn("(1650, 840, 1860, 840)", source, path)
            self.assertNotIn("title_y=837, subtitle_y=918", source, path)
            self.assertNotIn("(1650, 1020, 1860, 1020)", source, path)


    def test_special_topic_outro_has_visible_cta_panels_inside_safe_zone(self):
        branding = Path("media/branding.py").read_text(encoding="utf-8")
        special = Path("build_special_topic.py").read_text(encoding="utf-8")
        self.assertIn('panel_text = str(panel.get("text") or "").strip()', branding)
        self.assertIn('draw.text(', branding)
        self.assertIn('"text": "按讚・訂閱・開啟小鈴鐺"', special)
        self.assertIn('"text": "留言告訴我們下一集主題"', special)
        self.assertIn('"rectangle": (90, 735, 900, 855)', special)
        self.assertIn('"rectangle": (1020, 735, 1830, 855)', special)
        self.assertIn('title="感謝收聽《幣看深潛》', special)


    def test_review_frames_sample_opening_and_closing_brand_cards(self):
        source = Path("scripts/visual_quality_2.py").read_text(encoding="utf-8")
        self.assertIn("min(6.0, duration * 0.02)", source)
        self.assertIn("max(0.0, duration - 12.0)", source)
        self.assertIn("max(0.0, duration - 3.0)", source)
        self.assertIn("Always inspect the opening/closing brand cards", source)


    def test_ocr_ignores_punctuation_artifacts_and_footer_avatar_band(self):
        tsv = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            "5\t1\t1\t1\t1\t1\t589\t392\t20\t6\t96\t=\n"
            "5\t1\t1\t1\t2\t1\t600\t393\t284\t30\t96\tFIRSAshnorr\n"
            "5\t1\t1\t1\t3\t1\t1702\t899\t44\t106\t96\t(\n"
            "5\t1\t1\t1\t4\t1\t1718\t975\t26\t32\t96\t八\n"
        )
        with patch("scripts.visual_quality_2.subprocess.run", return_value=subprocess.CompletedProcess([], 0, tsv, "")):
            result = _ocr_review_frame("frame.jpg")
        self.assertTrue(result["available"])
        self.assertEqual(result["overlapping_text_pairs"], [])

    def test_ocr_ignores_nested_duplicate_recognition_on_adjacent_baselines(self):
        tsv = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            "5\t1\t1\t1\t1\t1\t1443\t397\t60\t29\t96\t與治理\n"
            "5\t1\t1\t1\t2\t1\t1428\t414\t40\t13\t96\t與治\n"
        )
        with patch("scripts.visual_quality_2.subprocess.run", return_value=subprocess.CompletedProcess([], 0, tsv, "")):
            result = _ocr_review_frame("frame.jpg")
        self.assertEqual(result["overlapping_text_pairs"], [])

    def test_final_outro_branding_overlap_is_advisory_not_a_hard_failure(self):
        from scripts.visual_quality_2 import _is_outro_branding_frame
        self.assertTrue(_is_outro_branding_frame({"timestamp_seconds": 932.867}, 935.867))
        self.assertFalse(_is_outro_branding_frame({"timestamp_seconds": 902.77}, 935.867))

    def test_quote_layout_hides_duplicate_title_when_quote_repeats_it(self):
        source = Path("revideo_engine/src/scenes/episode.tsx").read_text(encoding="utf-8")
        self.assertIn("layout === 'quote' && clean(scene.quote || body, 220) === title", source)
        self.assertIn("&& !duplicateQuoteTitle", source)

    def test_final_frame_ocr_checks_overlapping_text_boxes(self):
        source = Path("scripts/visual_quality_2.py").read_text(encoding="utf-8")
        self.assertIn("overlapping_text_pairs", source)
        self.assertIn("line_boxes.setdefault(line_key, []).append(item)", source)
        self.assertIn("for index, first in enumerate(grouped_lines)", source)
        self.assertIn("text_line_groups", source)
        self.assertIn("Do not compare word-level OCR boxes on the same baseline", source)
        self.assertIn('"text_overlap_frames": text_overlap_frames', source)


    def test_ocr_does_not_flag_adjacent_cjk_tokens_on_same_line(self):
        tsv = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            "5\t1\t1\t1\t1\t1\t100\t100\t80\t40\t96\t比特\n"
            "5\t1\t1\t1\t1\t2\t175\t100\t80\t40\t95\t幣看\n"
        )
        with patch("scripts.visual_quality_2.subprocess.run", return_value=subprocess.CompletedProcess([], 0, tsv, "")):
            result = _ocr_review_frame("frame.jpg")
        self.assertTrue(result["available"])
        self.assertEqual(result["text_line_groups"][0]["word_count"], 2)
        self.assertEqual(result["overlapping_text_pairs"], [])

    def test_ocr_does_not_fail_on_overlapping_word_boxes_within_one_cjk_line(self):
        tsv = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            "5\t1\t1\t1\t1\t1\t100\t100\t140\t50\t96\t第一段文字\n"
            "5\t1\t1\t1\t1\t2\t190\t100\t140\t50\t96\t第二段文字\n"
        )
        with patch("scripts.visual_quality_2.subprocess.run", return_value=subprocess.CompletedProcess([], 0, tsv, "")):
            result = _ocr_review_frame("frame.jpg")
        # Chinese OCR word boxes can overlap within one continuous rendered line.
        # Only collisions between distinct line regions should be blocking.
        self.assertEqual(result["overlapping_text_pairs"], [])

    def test_ocr_detects_material_overlap_between_distinct_lines(self):
        tsv = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            "5\t1\t1\t1\t1\t1\t100\t100\t200\t60\t96\t第一行\n"
            "5\t1\t1\t1\t2\t1\t130\t120\t200\t60\t96\t第二行\n"
        )
        with patch("scripts.visual_quality_2.subprocess.run", return_value=subprocess.CompletedProcess([], 0, tsv, "")):
            result = _ocr_review_frame("frame.jpg")
        self.assertEqual(len(result["overlapping_text_pairs"]), 1)
        self.assertGreaterEqual(result["overlapping_text_pairs"][0]["overlap_ratio_of_smaller_box"], 0.18)


if __name__ == "__main__":
    unittest.main()
