"""H7（Mo 2026-12-12）：一句旁白一張全幅畫面——場景全幅放場景、上面不疊
簡報卡片；數據段才切投影片、投影片背後不放 B-roll；Shorts 背景影片不循環、
蓋不滿改照片推鏡、視覺與文字分區。
"""

import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FullFrameSceneTests(unittest.TestCase):
    def test_broll_scene_payload_has_no_overlay_and_marks_full_frame(self):
        from media.revideo_renderer import _scene_payload

        payload = _scene_payload(
            {"title": "MVRV 是溫度計", "layout": "evidence",
             "lines": ["低於 1 不保證見底", "高於 3.5 不代表明天必跌"]},
            60.0, media_path="/production-assets/thermometer.mp4",
            media_role="broll")
        self.assertIsNone(payload["overlay"])
        self.assertIs(payload["fullFrameMedia"], True)

    def test_native_scene_payload_is_unchanged(self):
        from media.revideo_renderer import _scene_payload

        payload = _scene_payload(
            {"title": "MVRV 的四個冷熱區間", "layout": "comparison",
             "range_chart": {"edge_left": "＜1", "edge_right": "＞3.5",
                            "zones": [{"label": "平均虧損"}]}},
            60.0, media_role="native")
        self.assertIs(payload["fullFrameMedia"], False)
        self.assertEqual(payload["leftBigNumber"], "＜1")

    def test_data_slide_detection(self):
        from media.revideo_renderer import _is_data_slide_scene

        for layout in ("comparison", "document", "news", "data", "metrics",
                       "bar_comparison", "chart"):
            with self.subTest(layout=layout):
                self.assertTrue(_is_data_slide_scene({"layout": layout}))
        self.assertTrue(_is_data_slide_scene(
            {"layout": "evidence", "chart_spec": {"kind": "thermometer_gauge"}}))
        self.assertTrue(_is_data_slide_scene(
            {"layout": "evidence", "chart": {"points": [{"label": "A", "value": 1}]}}))
        for layout in ("evidence", "process_flow", "timeline_steps", "quote"):
            with self.subTest(layout=layout):
                self.assertFalse(_is_data_slide_scene({"layout": layout}))

    def test_effective_broll_path_drops_broll_for_data_slides_only(self):
        from media.revideo_renderer import _effective_broll_path

        self.assertIsNone(_effective_broll_path(
            {"layout": "comparison"}, "/tmp/broll.mp4"))
        self.assertIsNone(_effective_broll_path(
            {"layout": "evidence", "chart_spec": {"kind": "thermometer_gauge"}},
            "/tmp/broll.mp4"))
        self.assertEqual(_effective_broll_path(
            {"layout": "evidence", "lines": ["低於 1 不保證見底"]}, "/tmp/broll.mp4"),
            "/tmp/broll.mp4")

    def test_telemetry_reports_no_text_over_full_frame_media(self):
        from media.revideo_renderer import _scene_payload
        from media.slide_layout_telemetry import build_revideo_text_layout

        payload = _scene_payload(
            {"title": "MVRV 是溫度計", "layout": "evidence", "lines": ["低於 1 不保證見底"]},
            60.0, media_path="/production-assets/thermometer.mp4",
            media_role="broll")
        layout = build_revideo_text_layout(payload, 1)
        self.assertEqual(layout["element_count"], 0)
        self.assertEqual(layout["elements"], [])

    def test_episode_tsx_skips_fallback_overlay_for_full_frame(self):
        source = (ROOT / "revideo_engine" / "src" / "scenes" / "episode.tsx").read_text(encoding="utf-8")
        self.assertIn("isFullFrameMedia", source)
        self.assertIn("fullFrameMedia", source)
        # 全幅幕的 overlay 是空計畫，不是 fallback 標題卡。
        self.assertIn("const overlay: OverlayPlan = isFullFrameMedia", source)


class ShortsNoLoopTests(unittest.TestCase):
    def test_broll_background_video_has_no_loop_attribute(self):
        from media.story_slides import _broll_background_html

        clip = ROOT / "assets" / "generated" / "reusable" / "cat_laugh_react.mp4"
        html = _broll_background_html(str(clip))
        video_tag = html.split("<video")[1].split(">")[0]
        self.assertNotIn(" loop", video_tag)
        self.assertIn("autoplay", video_tag)

    def test_broll_background_image_uses_still_class(self):
        from media.story_slides import _broll_background_html

        # 圖片路徑走 img（以副檔名區分）；檔案須 ≥1024 bytes 才會被接受。
        import random
        import tempfile

        from PIL import Image

        random.seed(7)
        image = Image.new("RGB", (800, 800))
        image.putdata([
            (random.randrange(256), random.randrange(256), random.randrange(256))
            for _ in range(800 * 800)
        ])
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
            image.save(handle.name)
            path = handle.name
        try:
            html = _broll_background_html(path)
        finally:
            os.unlink(path)
        self.assertIn('class="broll broll-image"', html)

    def test_short_html_splits_visual_and_text_zones(self):
        import build_minimal_story

        page = {"big": "MVRV 是溫度計，不是水晶球",
                "lines": ["低於 1 不保證見底", "高於 3.5 不代表明天必跌"],
                "dialogue": []}
        html = build_minimal_story._short_html(page, [0.0, 1.0, 2.0])
        # 渲染後的 HTML 是單層大括號（原始碼 f-string 的 {{ }} 已展開）。
        visual = re.search(r"\.broll\{[^}]*height:(\d+)%", html)
        copy = re.search(r"\.copy\{[^}]*top:(\d+)px", html)
        self.assertIsNotNone(visual)
        self.assertIsNotNone(copy)
        visual_bottom = float(visual.group(1)) / 100 * 1920
        copy_top = float(copy.group(1))
        self.assertGreaterEqual(copy_top, visual_bottom)
        self.assertIn("shortStillZoom", html)
        self.assertNotIn("hideBroll", html)

    def test_short_video_duration_probe(self):
        import build_minimal_story

        clip = str(ROOT / "assets" / "generated" / "reusable" / "cat_laugh_react.mp4")
        duration = build_minimal_story._probe_short_media_duration_seconds(clip)
        self.assertIsNotNone(duration)
        self.assertAlmostEqual(duration, 3.0, delta=0.2)
        self.assertIsNone(
            build_minimal_story._probe_short_media_duration_seconds("/tmp/does-not-exist.mp4"))
        self.assertTrue(build_minimal_story._is_short_video_path(clip))
        self.assertFalse(build_minimal_story._is_short_video_path("/tmp/photo.jpg"))


if __name__ == "__main__":
    unittest.main()
