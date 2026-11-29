"""Regression tests for Mini Story narration-aligned title visibility."""

import unittest

from media.story_slides import _slide_html


class MiniStoryTitleTimingTests(unittest.TestCase):
    def test_title_remains_visible_for_full_page_context(self):
        rendered = _slide_html(
            {"big": "BTC 關鍵支撐與市場結構"},
            [0.0],
            None,
            "測試頁",
            slide_duration=18.0,
        )

        self.assertIn("animation: none !important; opacity: 1 !important", rendered)
        self.assertIn("--slide-duration:18.000s", rendered)
        self.assertNotIn("storyTitleLife 3.8s", rendered)
        self.assertNotIn("@keyframes storyTitleLife", rendered)


if __name__ == "__main__":
    unittest.main()
