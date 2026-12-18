import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import os

from scripts.visual_quality_2 import _ocr_review_frame, inspect_ass, export_review_frames, run_visual_quality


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

    def test_accepts_daily_renderer_bottom_center_anchor_at_1062(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "captions.ass"
            path.write_text(_ass([
                r"Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,{\an2\q2\pos(960,1062)}每日主片字幕"
            ]), encoding="utf-8")
            result = inspect_ass(path)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["event_count"], 1)
        self.assertEqual(result["errors"], [])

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
        # 字幕直接燒在 base 影片上（不再先 crop/pad safe_video），
        # 且只燒一次、之後才疊主持人。
        self.assertIn('filters = [f"[0:v]ass=', compositor)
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
        # 下跌趨勢色：第六輪淺底主題把深底霓虹 #FB7185 換成白底可讀的深紅。
        self.assertIn("#DC2626", source)
        self.assertIn("LIGHT_CHART_DOWN = \"#DC2626\"", source)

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
        self.assertIn('title="感謝收聽《幣圈報報》', special)


    def test_review_frames_sample_opening_and_closing_brand_cards(self):
        source = Path("scripts/visual_quality_2.py").read_text(encoding="utf-8")
        self.assertIn("min(6.0, duration * 0.02)", source)
        self.assertIn("max(0.0, duration - 12.0)", source)
        self.assertIn("max(0.0, duration - 3.0)", source)
        self.assertIn("Always inspect the opening/closing brand cards", source)


    def test_ocr_is_disabled_and_does_not_call_external_programs(self):
        result = _ocr_review_frame("missing-frame.jpg")
        self.assertFalse(result["enabled"])
        self.assertFalse(result["available"])
        self.assertEqual(result["warning"], "ocr_disabled_not_required")

    def test_visual_quality_pass_does_not_depend_on_ocr_availability(self):
        frames = {
            "frames": [{"timestamp_seconds": 1.0, "path": "frame.jpg"}],
            "duration_seconds": 2.0,
            "sample_count": 1,
        }
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            try:
                os.chdir(directory)
                with patch("scripts.visual_quality_2.inspect_ass", return_value={"status": "passed", "event_count": 1, "errors": []}):
                    with patch("scripts.visual_quality_2.export_review_frames", return_value=frames):
                        report = run_visual_quality("daily", "video.mp4", "subs.ass", "frames")
            finally:
                os.chdir(previous)
        self.assertEqual(report["status"], "passed")
        self.assertFalse(report["ocr_review"]["enabled"])
        self.assertEqual(report["ocr_review"]["unavailable_frame_count"], 1)

    def test_quote_layout_hides_duplicate_title_when_quote_repeats_it(self):
        source = Path("revideo_engine/src/scenes/episode.tsx").read_text(encoding="utf-8")
        self.assertIn("layout === 'quote' && clean(scene.quote || body, 220) === title", source)
        self.assertIn("&& !duplicateQuoteTitle", source)



if __name__ == "__main__":
    unittest.main()