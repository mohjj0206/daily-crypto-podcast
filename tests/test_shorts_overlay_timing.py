"""Regression tests for narration-length Shorts overlays."""

import inspect
import unittest

from media.short_renderer import render_short_video


class ShortsOverlayTimingTests(unittest.TestCase):
    def test_topic_overlays_do_not_disappear_after_fixed_five_seconds(self):
        source = inspect.getsource(render_short_video)

        self.assertIn("animation:none !important; opacity:1 !important; transform:none !important;", source)
        self.assertNotIn("animation:shortTextLife 5s", source)
        self.assertNotIn("animation:shortTextLife 5.5s", source)
        self.assertNotIn("animation:shortTextLife 4.8s", source)
        self.assertNotIn("@keyframes shortTextLife", source)


if __name__ == "__main__":
    unittest.main()
