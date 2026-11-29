"""Regression checks for readable, animated narration overlays on B-roll."""

import inspect
import unittest

from media import main_renderer, slide_renderer


class SlideReadabilityTests(unittest.TestCase):
    def test_overlay_title_uses_large_responsive_type(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("font-size: clamp(52px, 4.6vw, 84px)", source)
        self.assertIn("border-left: 9px solid #fbbf24", source)

    def test_spoken_content_uses_large_type_and_high_contrast(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("font-size: clamp(40px, 3vw, 56px)", source)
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
        self.assertIn("titleSize > 52", source)
        self.assertIn("const minBodySize = 38", source)
        self.assertIn("Math.max(minBodySize, bodySize - 2)", source)
        self.assertIn("Math.max(52, titleSize - 2)", source)



    def test_previous_spoken_overlay_is_removed_when_next_point_appears(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn('if (i === activeIndex) node.classList.add("is-active");', source)
        self.assertIn('else node.classList.add("is-hidden");', source)
        self.assertNotIn('if (i < activeIndex) node.classList.add("is-dimmed");', source)

    def test_readability_floor_prevents_tiny_auto_shrink(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        self.assertIn("const minBodySize = 38", source)
        self.assertIn("Math.max(52, titleSize - 2)", source)

    def test_slide_templates_do_not_force_fixed_editorial_labels(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)

        for fixed_label in (
            "CORE INSIGHT // 核心洞察",
            "關鍵價位與結構結論",
            "空方論點 ／ 籌碼風險",
            "多方反擊 ／ 支撐依據",
            "情境一：放量突破",
            "情境二：縮量回測",
            "情境三：跌破防守線",
        ):
            self.assertNotIn(fixed_label, source)

    def test_editorial_labels_are_optional_and_escaped(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)

        self.assertIn('slide_data.get("eyebrow")', source)
        self.assertIn('slide_data.get("chart_badge")', source)
        self.assertIn('slide_data.get("compare_positive_label")', source)
        self.assertIn('slide_data.get("compare_risk_label")', source)
        self.assertIn("html.escape", source)

    def test_incomplete_comparison_does_not_invent_a_counterpoint(self):
        source = inspect.getsource(slide_renderer.render_animated_slide)
        renderer_source = inspect.getsource(main_renderer.render_main_video)

        self.assertIn("not compare_positive or not compare_risk", source)
        self.assertIn('len(body_lines) > 1 else ""', renderer_source)
        self.assertNotIn("若關鍵均線或量能未能確認", renderer_source)


if __name__ == "__main__":
    unittest.main()
