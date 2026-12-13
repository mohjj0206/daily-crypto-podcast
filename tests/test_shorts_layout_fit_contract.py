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
            # B-R2：重點卡是絕對定位、全部疊在同一個 .points 框內，margin 在視覺上
            # 擠不出任何空隙，只會算進 panel.scrollHeight、製造溢出，所以是 0。
            'point.style.setProperty("margin", "0", "important")',
            'point.style.setProperty("padding", "4px 8px", "important")',
            'point.style.setProperty("line-height", "1.10", "important")',
        ):
            self.assertIn(declaration, source)
        self.assertIn("panel.scrollHeight <= panel.clientHeight + 1", source)
        self.assertNotIn('setProperty("min-height", "0px", "important")', source)
        self.assertIn("rect.bottom <= window.innerHeight * 0.90", source)
        self.assertNotIn("point.remove()", source)
        self.assertNotIn('point.style.display = "none"', source)

    def test_point_cards_do_not_translate_below_panel(self):
        # B-R2：未啟用的重點卡 translateY(24px) 會讓卡片底部伸出 .points 框，
        # 算進 panel.scrollHeight；面板高度是 auto，clientHeight 永遠等於內容高度，
        # 所以自適應縮字、截短文案都消不掉這段溢出（基準 A/B 同一組數字 284>276）。
        # 只留 scale 做淡入＋微縮進場，進場效果不變。
        source = inspect.getsource(short_renderer.render_short_video)
        self.assertIn('transform:scale(.97) !important', source)
        self.assertIn('transform:scale(1) !important', source)
        self.assertNotIn('transform:translateY(24px) scale(.97)', source)
        start = source.index('.short-stage .points li.is-active')
        block = source[start:start + 400]
        self.assertNotIn('translateY', block)


if __name__ == "__main__":
    unittest.main()
