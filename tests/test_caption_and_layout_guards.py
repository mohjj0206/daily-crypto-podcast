"""Cross-check the active caption and slide quality gates."""
import inspect
import unittest

from media import broadcast_subtitles, main_renderer, short_renderer, slide_capture, slide_renderer


class CaptionAndLayoutGuardTests(unittest.TestCase):
    def test_daily_report_uses_pixel_width_wrapping_and_center_position(self):
        source = inspect.getsource(main_renderer.render_main_video)
        self.assertIn("split_caption_by_pixel_width", source)
        self.assertIn(r"\an2\pos(960,965)", source)

    def test_broadcast_captions_use_pixel_width_and_explicit_center(self):
        source = inspect.getsource(broadcast_subtitles.write_broadcast_ass)
        self.assertIn("split_caption_by_pixel_width", source)
        self.assertIn(r"\\an2\\pos({MAIN_VIDEO_WIDTH // 2}", source)

    def test_shorts_refuse_audio_or_subtitle_timeline_mismatch(self):
        source = inspect.getsource(short_renderer.render_short_video)
        self.assertIn("short_audio.wav", source)
        self.assertIn("split_caption_by_pixel_width", source)
        self.assertIn("short_caption_max_width = SHORT_VIDEO_WIDTH - 160", source)
        self.assertIn("Shorts audio timeline mismatch", source)
        self.assertIn("Shorts subtitle timeline does not cover the full narration", source)
        self.assertIn("tolerance=0.35", source)

    def test_slide_capture_records_geometry_and_fails_on_overflow(self):
        source = inspect.getsource(slide_capture.capture_slide_video)
        self.assertIn("daily_slide_layout_audit.jsonl", source)
        self.assertIn("refusing to render cropped slide text", source)
        self.assertIn("frame.style.setProperty('left', '5%'", source)

    def test_slide_styles_center_titles_and_primary_content(self):
        source = inspect.getsource(slide_renderer)
        self.assertIn(".frame > h1 {{ width: 100%; text-align: center !important; }}", source)
        self.assertIn(".frame > .content > ul > li {{", source)
        self.assertIn("text-align: center !important;", source)


if __name__ == "__main__":
    unittest.main()
