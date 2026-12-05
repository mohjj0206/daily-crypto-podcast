"""Regression tests for accelerated, narration-synchronised browser capture."""
import os
import unittest
from unittest.mock import patch

from media.slide_capture import _capture_speed


class SlideCaptureSpeedTests(unittest.TestCase):
    def test_default_speed_is_two_times(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(_capture_speed(), 2.0)

    def test_speed_is_clamped_to_safe_range(self):
        with patch.dict(os.environ, {"SLIDE_CAPTURE_SPEED": "9"}):
            self.assertEqual(_capture_speed(), 2.0)
        with patch.dict(os.environ, {"SLIDE_CAPTURE_SPEED": "0.25"}):
            self.assertEqual(_capture_speed(), 1.0)

    def test_invalid_speed_uses_safe_default(self):
        with patch.dict(os.environ, {"SLIDE_CAPTURE_SPEED": "fast"}):
            self.assertEqual(_capture_speed(), 2.0)


    def test_layout_audit_uses_four_pixel_parent_rounding_tolerance(self):
        import inspect
        from media import slide_capture
        source = inspect.getsource(slide_capture.capture_slide_video)
        self.assertIn("const contentRoundingTolerancePx = 4;", source)
        self.assertIn("contentOverflowPx > contentRoundingTolerancePx", source)
        self.assertIn("content_overflow_px:contentOverflowPx", source)
        self.assertIn("fit_failures:window.__slideFitAudit || []", source)

if __name__ == "__main__":
    unittest.main()
