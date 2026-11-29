"""Regression tests for Mini Story narration-aligned title visibility."""

import unittest

from media.story_slides import _slide_html


class MiniStoryTitleTimingTests(unittest.TestCase):
    def test_broll_background_does_not_interleave_with_story_content(self):
        rendered = _slide_html(
            {"big": "BTC 關鍵支撐與市場結構"},
            [0.0],
            "unused-placeholder.mp4",
            "測試頁",
            slide_duration=18.0,
        )

        self.assertIn("object-fit: cover; z-index: 2; opacity: 1;", rendered)
        self.assertNotIn("@keyframes storyBrollInterlude", rendered)
        self.assertNotIn("@keyframes storySlideInterlude", rendered)
        self.assertNotIn("stage.has-broll .content", rendered)
        self.assertNotIn("--broll-cycle", rendered)
        self.assertNotIn("has-broll", rendered)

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
