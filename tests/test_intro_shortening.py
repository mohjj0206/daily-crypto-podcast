"""片頭長度回歸測試（Mo 2026-12-16 定版）。

總片頭統一 10 秒（Hook 4＋品牌動畫 6，導讀卡取消），日報與
喵懂幣圈／好書深潛一致。字幕與章節時間軸必須跟著片頭長度走，
不得殘留 19.5／5／8 秒偏移。Hook 卡主標事實＋副標疑問兩行。
"""
import unittest
from pathlib import Path

from media.branding import (
    DAILY_INTRO_SECONDS,
    HOOK_CARD_SECONDS,
    LONGFORM_INTRO_SECONDS,
    intro_plan,
)
from media.timeline import NarrationTimeline


class IntroShorteningTests(unittest.TestCase):
    def test_intro_totals_within_approved_caps(self):
        self.assertEqual(DAILY_INTRO_SECONDS, 10.0)
        self.assertEqual(LONGFORM_INTRO_SECONDS, 10.0)
        self.assertEqual(HOOK_CARD_SECONDS, 4.0)

    def test_intro_plan_hook_first_no_bridge(self):
        daily = intro_plan(DAILY_INTRO_SECONDS)
        self.assertEqual(daily["hook_seconds"], 4.0)
        self.assertEqual(daily["brand_seconds"], 6.0)
        self.assertEqual(daily["bridge_seconds"], 0.0)
        self.assertEqual(daily["total_seconds"], 10.0)
        longform = intro_plan(LONGFORM_INTRO_SECONDS)
        self.assertEqual(longform["brand_seconds"], 6.0)
        self.assertEqual(longform["bridge_seconds"], 0.0)
        with self.assertRaises(ValueError):
            intro_plan(4.0)

    def test_subtitle_timeline_starts_after_hook_card(self):
        # 新順序：hook 卡 4 秒後直接進重點段旁白，字幕 4 秒起。
        timeline = NarrationTimeline(start_time=HOOK_CARD_SECONDS)
        start, end = timeline.append("女", 4.0)
        self.assertEqual(start, 4.0)
        self.assertEqual(end, 8.0)

    def test_daily_paths_use_short_intro_without_bridge_segment(self):
        scene = Path("media/scene_engine/renderer.py").read_text(encoding="utf-8")
        self.assertIn("DAILY_INTRO_SECONDS as INTRO_BRAND", scene)
        self.assertNotIn('"topic_bridge.mp4"', scene)
        self.assertIn("target_duration=INTRO_BRAND", scene)
        main = Path("media/main_renderer.py").read_text(encoding="utf-8")
        self.assertIn("intro_animation_duration = DAILY_INTRO_SECONDS", main)
        self.assertIn("topic_bridge_duration = 0.0", main)
        self.assertNotIn('("topic_bridge.mp4"', main)

    def test_longform_paths_use_ten_second_intro(self):
        mini = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn("intro_animation_duration = LONGFORM_INTRO_SECONDS", mini)
        self.assertNotIn('("topic_bridge.mp4"', mini)
        book = Path("media/book_deep_dive_branding.py").read_text(encoding="utf-8")
        self.assertIn("INTRO_SECONDS = LONGFORM_INTRO_SECONDS", book)
        self.assertNotIn("INTRO_SECONDS = 19.5", book)

    def test_hook_title_leading_decimal_not_eaten_as_numbering(self):
        from scripts.text import clean_slide_title

        self.assertEqual(
            clean_slide_title("60.7%比特幣在虧損：11年最慘"),
            "60.7%比特幣在虧損：11年最慘",
        )
        self.assertEqual(clean_slide_title("1. 市場焦點"), "市場焦點")

    def test_daily_chapters_follow_ten_second_intro(self):
        from media.main_renderer import build_daily_chapters

        starts = {1: 4.0, 2: 40.0, 3: 75.0, 4: 110.0}
        titles = ["開場結論", "市場數據", "新聞拆解", "明日觀察"]
        entries, lines = build_daily_chapters(
            starts, titles, 4,
            has_intro_video=True,
            intro_animation_duration=4.0 + 12.0 + DAILY_INTRO_SECONDS,
            outro_start_seconds=140.0,
            video_duration_seconds=152.0,
        )
        self.assertEqual(entries[0], (0.0, "主題動畫片頭"))
        # 首張圖卡 4 秒上屏（重點段），與首章間隔未滿 10 秒併入首章，
        # 不製造短章節、不重複邊界。
        self.assertNotIn(4.0, [start for start, _ in entries])
        self.assertIn("00:40 市場數據", lines)


if __name__ == "__main__":
    unittest.main()
