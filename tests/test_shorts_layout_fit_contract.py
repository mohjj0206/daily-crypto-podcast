import inspect
import unittest

from media import short_renderer


class DailyShortsAdaptiveLayoutContractTests(unittest.TestCase):
    def test_adaptive_geometry_overrides_important_stylesheet_rules(self):
        source = inspect.getsource(short_renderer.render_short_video)
        self.assertIn('panel.style.setProperty("top", "25%", "important")', source)
        self.assertIn('panel.style.setProperty("max-height", "47%", "important")', source)
        self.assertIn('panel.style.setProperty("top", "22%", "important")', source)
        self.assertIn('panel.style.setProperty("max-height", "52%", "important")', source)
        self.assertIn('panel.style.setProperty("top", "20%", "important")', source)
        self.assertIn('panel.style.setProperty("max-height", "54%", "important")', source)

    def test_compact_pass_overrides_important_content_rules_without_dropping_beats(self):
        source = inspect.getsource(short_renderer.render_short_video)
        for declaration in (
            'panel.style.setProperty("padding", "14px 16px", "important")',
            'symbol.style.setProperty("font-size", "24px", "important")',
            'min-height:210px !important',
            'point.style.setProperty("padding", "8px 10px", "important")',
            'point.style.setProperty("line-height", "1.18", "important")',
            'panel.style.setProperty("padding", "8px 12px", "important")',
            'point.style.setProperty("margin", "5px 0", "important")',
            'point.style.setProperty("padding", "4px 8px", "important")',
            'point.style.setProperty("line-height", "1.10", "important")',
        ):
            self.assertIn(declaration, source)
        self.assertIn("panel.scrollHeight <= panel.clientHeight + 1", source)
        self.assertNotIn('setProperty("min-height", "0px", "important")', source)
        self.assertIn("rect.bottom <= window.innerHeight * 0.90", source)
        self.assertNotIn("point.remove()", source)
        self.assertNotIn('point.style.display = "none"', source)


if __name__ == "__main__":
    unittest.main()
