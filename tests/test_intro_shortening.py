"""片頭縮短回歸測試（Mo 2026-12-16 核准）。

日報片頭總長約 5 秒（Hook 3＋品牌閃現 2，導讀卡取消）；
喵懂幣圈／好書深潛等長片總片頭不超過 8 秒（Hook 3＋品牌 5）。
字幕與章節時間軸必須跟著新片頭長度走，不得殘留 19.5 秒偏移。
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
        self.assertEqual(DAILY_INTRO_SECONDS, 5.0)
        self.assertLessEqual(LONGFORM_INTRO_SECONDS, 8.0)
        self.assertEqual(HOOK_CARD_SECONDS, 3.0)

    def test_intro_plan_hook_first_no_bridge(self):
        daily = intro_plan(DAILY_INTRO_SECONDS)
        self.assertEqual(daily["hook_seconds"], 3.0)
        self.assertEqual(daily["brand_seconds"], 2.0)
        self.assertEqual(daily["bridge_seconds"], 0.0)
        self.assertEqual(daily["total_seconds"], 5.0)
        longform = intro_plan(LONGFORM_INTRO_SECONDS)
        self.assertEqual(longform["brand_seconds"], 5.0)
        self.assertEqual(longform["bridge_seconds"], 0.0)
        with self.assertRaises(ValueError):
            intro_plan(3.0)

    def test_subtitle_timeline_starts_at_new_intro_end(self):
        timeline = NarrationTimeline(start_time=DAILY_INTRO_SECONDS)
        start, end = timeline.append("女", 4.0)
        self.assertEqual(start, 5.0)
        self.assertEqual(end, 9.0)

    def test_daily_paths_use_short_intro_without_bridge_segment(self):
        scene = Path("media/scene_engine/renderer.py").read_text(encoding="utf-8")
        self.assertIn("DAILY_INTRO_SECONDS as INTRO_TOTAL", scene)
        self.assertNotIn('"topic_bridge.mp4"', scene)
        self.assertIn("target_duration=INTRO_TOTAL", scene)
        main = Path("media/main_renderer.py").read_text(encoding="utf-8")
        self.assertIn("intro_animation_duration = DAILY_INTRO_SECONDS", main)
        self.assertIn("topic_bridge_duration = 0.0", main)
        self.assertNotIn('("topic_bridge.mp4"', main)

    def test_longform_paths_use_eight_second_intro(self):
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

    def test_daily_chapters_follow_five_second_intro(self):
        from media.main_renderer import build_daily_chapters

        starts = {1: 5.0, 2: 40.0, 3: 75.0, 4: 110.0}
        titles = ["開場結論", "市場數據", "新聞拆解", "明日觀察"]
        entries, lines = build_daily_chapters(
            starts, titles, 4,
            has_intro_video=True,
            intro_animation_duration=DAILY_INTRO_SECONDS,
            outro_start_seconds=140.0,
            video_duration_seconds=152.0,
        )
        self.assertEqual(entries[0], (0.0, "主題動畫片頭"))
        # 首張圖卡 5 秒上屏，與首章間隔 <10 秒，併入首章不另建邊界
        self.assertNotIn(5.0, [start for start, _ in entries])
        self.assertIn("00:40 市場數據", lines)


if __name__ == "__main__":
    unittest.main()
