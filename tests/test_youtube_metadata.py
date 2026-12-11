"""Offline tests for YouTube metadata helpers."""

import unittest

from scripts.youtube_metadata import (
    _generate_yt_chapters,
    _generate_yt_highlights,
    _generate_yt_title,
)


class YouTubeMetadataTests(unittest.TestCase):
    def test_title_fallback_uses_editorial_topic(self):
        title = _generate_yt_title(
            {"cur_p": 0, "btc_pct": 0, "fng_num": None},
            {
                "core_conflict": "比特幣長期持有者正在改變供給結構",
                "opening_hook": "市場忽略的關鍵變化",
                "editorial_lead": "從鏈上證據重新理解供給",
            },
            "",
            is_test=True,
        )
        self.assertTrue(title.endswith("｜幣看深潛"))
        self.assertIn("比特幣長期持有者", title)

    def test_highlights_follow_actual_editorial_and_slides(self):
        highlights = _generate_yt_highlights(
            {},
            {"core_conflict": "供給變化是否正在改寫市場結構"},
            ["長期持有者成本分布", "休眠地址重新活躍"],
            is_test=True,
        )
        self.assertEqual(len(highlights), 3)
        self.assertTrue(highlights[0].startswith("核心問題："))
        self.assertTrue(highlights[1].startswith("本集拆解："))

    def test_chapters_follow_explicit_slide_anchors(self):
        chapters = _generate_yt_chapters(
            "[SLIDE_1]比特幣供給結構正在變化\n"
            "[SLIDE_2]休眠地址開始重新活躍",
            ["供給結構", "休眠地址"],
            intro_duration=15.0,
        )
        self.assertEqual(len(chapters), 2)
        self.assertEqual(chapters[0], "00:00 供給結構")
        self.assertTrue(chapters[1].startswith("00:"))


if __name__ == "__main__":
    unittest.main()
