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
        self.assertIn("originalSize * 0.55", self.source)
        self.assertIn("const minBodySize = 18;", self.source)

    def test_failed_layout_keeps_original_geometry_for_diagnostics(self):
        self.assertIn("window.__slideLayoutFailure", self.source)
        self.assertIn("overflowingItems: failureItems", self.source)
        self.assertNotIn('frame.style.overflow = "visible"', self.source)


if __name__ == "__main__":
    unittest.main()
