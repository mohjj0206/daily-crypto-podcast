"""Regression tests for the shared Daily / Mini Story slide fitting logic."""
from pathlib import Path
import unittest


class SlideLayoutFittingSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path("media/slide_renderer.py").read_text(encoding="utf-8")

    def test_renderer_template_remains_valid_python(self):
        compile(self.source, "media/slide_renderer.py", "exec")

    def test_inline_highlights_inherit_fitted_parent_font_size(self):
        self.assertIn('return display !== "inline" && display !== "contents";', self.source)
        self.assertIn("Scale block-level text owners only.", self.source)

    def test_long_quotes_can_reclaim_padding_and_fit_to_readable_floor(self):
        self.assertIn(".frame.fit-compact .impact-quote-box", self.source)
        self.assertIn(".frame.fit-tight .impact-quote-box", self.source)
        self.assertIn(".frame.fit-min .impact-quote-box", self.source)
        self.assertIn("originalSize * 0.45", self.source)
        self.assertIn("const minBodySize = 18;", self.source)

    def test_failed_layout_keeps_original_geometry_for_diagnostics(self):
        self.assertIn("window.__slideLayoutFailure", self.source)
        self.assertIn("overflowingItems: failureItems", self.source)
        self.assertNotIn('frame.style.overflow = "visible"', self.source)

    def test_every_reveal_state_is_measured_before_capture(self):
        self.assertIn("for (let revealIndex = 0; revealIndex < nodes.length; revealIndex++)", self.source)
        self.assertIn("failed_state_count: stateFailures.length", self.source)
        self.assertIn("window.__slideLayoutStateAudit", self.source)

    def test_visual_side_panel_is_not_mistaken_for_main_content_overflow(self):
        self.assertIn('if (el.closest(".visual-panel")) return false;', self.source)
        self.assertIn("(content.contains(item) && (", self.source)
        self.assertIn("rect.top < contentBox.top - 1", self.source)
        self.assertIn("rect.right > contentBox.right - 1", self.source)
        self.assertIn("visualPanelOutsideSafeArea", self.source)

    def test_visual_composition_reserves_capture_bottom_safe_area(self):
        source = Path("media/visual_composition.py").read_text(encoding="utf-8")
        self.assertIn("box-sizing:border-box; padding-bottom:12px;", source)

    def test_fitter_checks_actual_content_container_edges_and_ultra_compact_fallback(self):
        self.assertIn("rect.bottom > contentBox.bottom - 12", self.source)
        self.assertIn("rect.right > contentBox.right - 1", self.source)
        self.assertIn('frame.classList.add("fit-ultra")', self.source)
        self.assertIn("attempt < 24", self.source)

    def test_capture_fits_against_final_container_and_rejects_later_reveal_overflow(self):
        source = Path("media/slide_capture.py").read_text(encoding="utf-8")
        self.assertIn("window.prepareSlideLayout && window.prepareSlideLayout()", source)
        self.assertIn("failed_state_count", source)
        self.assertIn("reveal_state_audit:window.__slideLayoutStateAudit || null", source)

    def test_capture_audit_reports_visual_panel_safe_area(self):
        source = Path("media/slide_capture.py").read_text(encoding="utf-8")
        self.assertIn("visual_panel_safe_area:visualPanelSafeArea", source)


if __name__ == "__main__":
    unittest.main()
