"""Real Chromium smoke tests for the Mini Story editorial renderer."""
import unittest

from media.story_slides import _slide_html


def _launch_chromium_or_skip(test_case, playwright):
    """Playwright 套件在、但 Chromium 執行檔未下載時 skip 而非 error
    （環境缺失；validate 的 test profile 會裝 Chromium，仍會真跑）。"""
    try:
        return playwright.chromium.launch(headless=True, args=["--no-sandbox"])
    except Exception as error:  # playwright.sync_api.Error
        message = str(error)
        if "Executable doesn't exist" in message or "playwright install" in message:
            test_case.skipTest("Chromium executable not installed in this environment")
        raise


class StoryBrowserRenderTests(unittest.TestCase):
    def test_long_mixed_language_insight_does_not_overflow_horizontally(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Playwright is not installed in this environment")

        document = _slide_html(
            {
                "big": "市場研究結論",
                "layout": "comparison",
                "lines": [
                    "前面我們談的是比特幣熊市與市場疲弱。最後一篇文章，Theia Research 提出五年熊市與十年長牛的不同論點"
                ],
            },
            [0.0],
            None,
            "水平溢位回歸測試",
            slide_duration=8.0,
        )
        with sync_playwright() as playwright:
            browser = _launch_chromium_or_skip(self, playwright)
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            page.set_content(document, wait_until="load")
            page.evaluate("window.startRevealTimeline()")
            page.wait_for_timeout(250)
            measurements = page.evaluate("""() => Array.from(document.querySelectorAll(".insight")).map(node => ({
                text: node.innerText,
                width: node.clientWidth,
                scrollWidth: node.scrollWidth,
                childWidth: node.firstElementChild ? node.firstElementChild.clientWidth : 0,
                childScrollWidth: node.firstElementChild ? node.firstElementChild.scrollWidth : 0
            }))""")
            self.assertTrue(measurements)
            for item in measurements:
                with self.subTest(text=item["text"]):
                    self.assertLessEqual(item["scrollWidth"], item["width"] + 2, item)
                    self.assertLessEqual(item["childScrollWidth"], item["childWidth"] + 2, item)
            browser.close()

    def test_comparison_card_and_cumulative_reveal_render_in_chromium(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Playwright is not installed in this environment")

        document = _slide_html(
            {
                "big": "多空情境比較",
                "chapter_title": "第三幕：市場推演",
                "slide_type": "comparison",
                "layout": "comparison",
                "lines": ["多頭需求增加帶來支撐", "空頭供給壓力仍未解除"],
            },
            [0.0, 3.0],
            None,
            "第 3 頁",
            slide_duration=8.0,
        )
        with sync_playwright() as playwright:
            browser = _launch_chromium_or_skip(self, playwright)
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            page.set_content(document, wait_until="load")
            page.evaluate("window.startRevealTimeline()")
            page.wait_for_timeout(250)
            first_state = page.evaluate("""() => {
                const content = document.querySelector(".content");
                const first = document.querySelectorAll(".insight")[0];
                const second = document.querySelectorAll(".insight")[1];
                const style = getComputedStyle(content);
                return {
                    background: style.backgroundColor,
                    border: style.borderTopWidth,
                    firstVisible: getComputedStyle(first).visibility === "visible",
                    secondVisible: getComputedStyle(second).visibility === "visible",
                    contentBottom: content.getBoundingClientRect().bottom,
                    stageHeight: document.querySelector(".stage").clientHeight
                };
            }""")
            self.assertEqual(first_state["background"], "rgba(0, 0, 0, 0)")
            self.assertEqual(first_state["border"], "0px")
            self.assertTrue(first_state["firstVisible"])
            self.assertFalse(first_state["secondVisible"])
            self.assertLessEqual(first_state["contentBottom"], first_state["stageHeight"] * 0.82)

            page.wait_for_timeout(3100)
            second_state = page.evaluate("""() => {
                const nodes = Array.from(document.querySelectorAll(".insight"));
                return nodes.map(node => ({
                    visible: getComputedStyle(node).visibility === "visible",
                    opacity: Number(getComputedStyle(node).opacity),
                    active: node.classList.contains("active"),
                    done: node.classList.contains("done")
                }));
            }""")
            self.assertTrue(second_state[0]["visible"])
            self.assertTrue(second_state[0]["done"])
            self.assertTrue(second_state[1]["visible"])
            self.assertTrue(second_state[1]["active"])
            browser.close()


if __name__ == "__main__":
    unittest.main()
