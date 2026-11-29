"""Regression checks for readable, animated narration overlays on B-roll."""

import inspect
import unittest

from media import slide_renderer


class SlideReadabilityTests(unittest.TestCase):
    def test_overlay_title_uses_large_responsive_type(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("font-size: clamp(42px, 4.2vw, 76px)", source)
        self.assertIn("border-left: 9px solid #fbbf24", source)

    def test_spoken_content_uses_large_type_and_high_contrast(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("font-size: clamp(30px, 2.65vw, 46px)", source)
        self.assertIn("text-shadow: 0 3px 18px rgba(0,0,0,.98)", source)

    def test_active_content_has_colored_glass_card_treatment(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn(".slide-stage .reveal-node.is-active", source)
        self.assertIn("backdrop-filter: blur(8px)", source)
        self.assertIn("rgba(76,18,36,.91)", source)
        self.assertIn("rgba(6,70,54,.90)", source)

    def test_main_renderer_has_no_obsolete_interlude_state(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertNotIn("@keyframes brollInterlude", source)
        self.assertNotIn("@keyframes slideInterlude", source)
        self.assertNotIn(".broll-veil", source)
        self.assertNotIn("--broll-cycle", source)

    def test_title_and_active_reveal_remain_visible_until_timeline_advances(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertNotIn("@keyframes spokenTitleLife", source)
        self.assertNotIn("@keyframes contentPopFade", source)
        self.assertNotIn("animation:contentPopFade 4.8s", source)
        self.assertIn("animation:none !important; opacity:1 !important; transform:none !important;", source)

    def test_overflow_fallback_does_not_shrink_text_to_tiny_sizes(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("titleSize > 42", source)
        self.assertIn("const minBodySize = 28", source)
        self.assertIn("Math.max(minBodySize, bodySize - 2)", source)


if __name__ == "__main__":
    unittest.main()
