import inspect
import unittest

from media import story_capture, story_slides


class MiniStoryHorizontalOverflowRegressionTests(unittest.TestCase):
    def test_story_insight_flex_text_can_shrink_inside_grid_columns(self):
        rendered = story_slides._slide_html(
            {
                "big": "長標題測試",
                "lines": [
                    "這是一段很長的繁體中文內容，用來驗證三欄流程版型不會被 flex 子元素的 min-content 寬度撐開"
                ],
                "layout": "process_flow",
            },
            [0.0],
            None,
            "水平溢位測試",
            slide_duration=8.0,
        )
        self.assertIn(
            ".insight > span { display:block; box-sizing:border-box; width:100%; min-width:0; max-width:100%; white-space:normal; overflow-wrap:anywhere; word-break:break-word; }",
            rendered,
        )
        self.assertIn(".big { min-width:0;", rendered)

    def test_story_capture_fits_and_reports_unclipped_text_box_overflow(self):
        source = inspect.getsource(story_capture.render_slide_video)
        self.assertIn("const hasTextBoxOverflow = el =>", source)
        self.assertIn("hasTextBoxOverflow(el) || hasClippedScrollContent(el)", source)
        self.assertIn("scrollWidth: el.scrollWidth", source)
        self.assertIn('overflowAxis: el.scrollWidth > el.clientWidth + 2', source)


if __name__ == "__main__":
    unittest.main()
