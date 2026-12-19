"""2026-12-19 日報引流 Shorts 三跑超時（46.3/47.4/55.7s）修復回歸。

1. 稿長硬上限：旁白 ≤185 字／預估 ≤40s，成片 ≤45s。
2. 說明第一行主片連結、免責在後；核心問題行不截斷殘字。
3. 字幕清理保留數字負號。
4. 第一幀大衝突數字抽取（只取既有文字、不編造）。
"""
import unittest

from media.short_strategy import (
    SHORT_MAX_NARRATION_CHARS, SHORT_MAX_NARRATION_SECONDS,
    SHORT_MAX_TOTAL_SECONDS, estimate_short_narration_seconds,
    extract_conflict_number, short_script_char_count,
    short_script_within_budget,
)
from media.subtitles import clean_caption_text
from scripts.youtube_metadata import (
    _generate_yt_highlights, build_funnel_short_description,
)


class ShortsDurationBudgetTests(unittest.TestCase):
    def test_limits_are_45_total_40_narration(self):
        self.assertEqual(SHORT_MAX_TOTAL_SECONDS, 45.0)
        self.assertEqual(SHORT_MAX_NARRATION_SECONDS, 40.0)
        self.assertLessEqual(SHORT_MAX_NARRATION_CHARS, 200)

    def test_old_250_char_script_is_over_budget(self):
        script = "男：" + "市" * 125 + "\n女：" + "場" * 125
        self.assertEqual(short_script_char_count(script), 250)
        self.assertGreater(estimate_short_narration_seconds(script), 40.0)
        self.assertFalse(short_script_within_budget(script))

    def test_170_char_script_within_budget(self):
        script = "男：" + "市" * 85 + "\n女：" + "場" * 85
        self.assertTrue(short_script_within_budget(script))
        self.assertLessEqual(estimate_short_narration_seconds(script), 40.0)


class CaptionSignTests(unittest.TestCase):
    def test_negative_number_keeps_sign(self):
        self.assertIn("-2", clean_caption_text("小摩動能摔破 -2，極端看空"))
        self.assertIn("-0.13", clean_caption_text("MVRV 跌到 -0.13"))
        self.assertIn("－2", clean_caption_text("摔破－2"))

    def test_plain_punctuation_still_cleaned(self):
        self.assertEqual(clean_caption_text("你好，世界。"), "你好 世界")


class FunnelDescriptionTests(unittest.TestCase):
    def test_first_line_is_main_link_disclaimer_after(self):
        desc = build_funnel_short_description(
            "https://www.youtube.com/watch?v=Q4yEHbpE1EY",
            "快訊本文\n#Shorts")
        lines = desc.splitlines()
        self.assertIn("https://www.youtube.com/watch?v=Q4yEHbpE1EY", lines[0])
        self.assertGreater(desc.index("不構成投資建議"),
                           desc.index("watch?v="))

    def test_core_question_not_truncated_mid_word(self):
        core = ("小摩動能指標摔破負二創歷史最低，機構空單創紀錄，"
                "Waystone 正以提案反擊 Tripwire 規則，市場分歧擴大")
        highlights = _generate_yt_highlights(
            {}, {"core_conflict": core}, [], is_test=True)
        self.assertIn(core, highlights[0])


class ConflictNumberTests(unittest.TestCase):
    def test_prefers_signed_number(self):
        self.assertEqual(
            extract_conflict_number("量子威脅", "小摩動能摔破 -2 極端看空"),
            "-2")

    def test_percent_and_units(self):
        self.assertEqual(
            extract_conflict_number("現貨爆量34%反彈5%"), "34%")

    def test_no_number_no_fabrication(self):
        self.assertEqual(extract_conflict_number("市場分歧擴大"), "")
        self.assertEqual(extract_conflict_number("2026年展望"), "")


if __name__ == "__main__":
    unittest.main()
