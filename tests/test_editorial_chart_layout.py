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

    def test_editorial_chart_title_is_not_microtext(self):
        self.assertGreaterEqual(chart_maker.EDITORIAL_CHART_TITLE_FONT_SIZE, 18)


if __name__ == "__main__":
    unittest.main()
