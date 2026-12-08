"""Regression tests for editorial chart layout constraints."""
import unittest

import chart_maker


class EditorialChartLayoutTests(unittest.TestCase):
    def test_editorial_chart_reserves_bottom_twenty_percent_for_subtitles_and_hosts(self):
        left, bottom, right, top = chart_maker.EDITORIAL_CHART_CONTENT_RECT
        self.assertGreaterEqual(bottom, 0.20)
        self.assertGreater(left, 0.0)
        self.assertLess(right, 1.0)
        self.assertLess(top, 1.0)

    def test_technical_chart_limits_date_ticks_and_uses_short_labels(self):
        source = __import__("inspect").getsource(chart_maker.generate_technical_charts)
        self.assertIn("AutoDateLocator(minticks=4, maxticks=6)", source)
        self.assertIn('DateFormatter("%m/%d")', source)
        self.assertIn('labelrotation=0', source)

    def test_technical_chart_uses_readable_title_and_compact_axis_labels(self):
        self.assertGreaterEqual(chart_maker.TECH_CHART_TITLE_FONT_SIZE, 16)
        self.assertLessEqual(chart_maker.TECH_CHART_TICK_FONT_SIZE, 14)


if __name__ == "__main__":
    unittest.main()
