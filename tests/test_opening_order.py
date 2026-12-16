"""開頭順序回歸測試（Mo 2026-12-16 10:43）。

hook 卡 → 重點段旁白（完整句 8–15 秒）→ 品牌片頭 10 秒 →
簡報接著繼續，重點段不重複；字幕偏移與章節不重複。
"""
import unittest
from pathlib import Path

from media.branding import (
    BRAND_INTRO_SECONDS, HOOK_CARD_SECONDS, KEY_POINT_MAX_SECONDS,
    KEY_POINT_MIN_SECONDS, OPENING_ORDER, TRANSITION_FADE_SECONDS,
    extract_transition_topic, opening_plan, pick_opening_transition)
from media.subtitles import validate_caption_timeline
from media.timeline import NarrationTimeline


class OpeningOrderTests(unittest.TestCase):
    def test_order_and_anchors(self):
        plan = opening_plan([6.0, 6.0, 20.0, 20.0])
        self.assertEqual(plan["order"], ("hook", "key_point",
                                         "transition", "brand_intro",
                                         "resume", "briefing"))
        self.assertEqual(plan["order"], OPENING_ORDER)
        self.assertEqual(plan["hook_seconds"], HOOK_CARD_SECONDS)
        self.assertEqual(plan["brand_seconds"], BRAND_INTRO_SECONDS)
        self.assertEqual(plan["speech_start_seconds"], 4.0)
        self.assertEqual(plan["brand_start_seconds"], 4.0 + 12.0)
        self.assertEqual(plan["briefing_start_seconds"], 4.0 + 12.0 + 10.0)

    def test_key_point_complete_sentences_within_bounds(self):
        # 累計完整句落在 8–15 秒，不切半句、不超上限硬湊。
        plan = opening_plan([6.0, 6.0, 6.0, 30.0])
        self.assertEqual(plan["key_point_segments"], 2)
        self.assertTrue(KEY_POINT_MIN_SECONDS <= plan["key_point_seconds"]
                        <= KEY_POINT_MAX_SECONDS)
        # 第一句已超上限：只取第一句（完整句優先於秒數上限）。
        plan = opening_plan([18.0, 5.0])
        self.assertEqual(plan["key_point_segments"], 1)
        # 短句累計到下限為止。
        plan = opening_plan([3.0, 3.0, 3.0, 3.0, 30.0])
        self.assertEqual(plan["key_point_segments"], 4)
        self.assertEqual(plan["key_point_seconds"], 12.0)

    def test_subtitle_offset_with_brand_gap(self):
        plan = opening_plan([6.0, 6.0, 20.0])
        timeline = NarrationTimeline(start_time=plan["hook_seconds"])
        events = []
        for idx, dur in enumerate([6.0, 6.0, 20.0]):
            if idx == plan["key_point_segments"]:
                timeline.advance(plan["brand_seconds"])
            start, end = timeline.append("女", dur)
            events.append({"start_seconds": start, "end_seconds": end,
                           "text": f"句{idx}"})
        self.assertEqual(events[0]["start_seconds"], 4.0)
        self.assertEqual(events[2]["start_seconds"], 26.0)
        check = validate_caption_timeline(
            events, 4.0, timeline.cursor,
            allowed_gaps=[(plan["brand_start_seconds"],
                           plan["briefing_start_seconds"])])
        self.assertEqual(check["covered_seconds"], 32.0)
        # 未宣告的缺口仍被擋。
        with self.assertRaises(RuntimeError):
            validate_caption_timeline(events, 4.0, timeline.cursor)

    def test_daily_paths_insert_brand_after_key_point(self):
        for path in ("media/scene_engine/renderer.py",
                     "media/main_renderer.py"):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIn("opening_plan(", source, path)
            self.assertIn("insert_clip_at_offset(", source, path)
            self.assertIn('"hook_card.mp4"', source, path)
            self.assertIn('"intro_body.mp4"', source, path)
            self.assertIn("allowed_gaps=", source, path)
            self.assertIn("exclude_intervals=", source, path)

    def test_transition_line_rotation_and_topic(self):
        # 另一位主持接話、主題嵌入、同 seed 同句、跨集輪替不罐頭。
        role, text = pick_opening_transition("2026-12-16|a", "比特幣", "女")
        self.assertEqual(role, "男")
        self.assertIn("比特幣", text)
        self.assertEqual(
            (role, text),
            pick_opening_transition("2026-12-16|a", "比特幣", "女"))
        lines = {pick_opening_transition(f"day{i}", "比特幣", "")[1]
                 for i in range(14)}
        self.assertGreaterEqual(len(lines), 4)
        # 無主題/主題太長走 fallback，不嵌怪句。
        _, text = pick_opening_transition("x", "這是一個非常長的主題名稱喔", "")
        self.assertNotIn("非常長", text)
        self.assertEqual(
            extract_transition_topic("比特幣虧損，ETF跑不跑"), "比特幣")
        self.assertEqual(extract_transition_topic("今天天氣很好"), "")
        # 轉折秒數進時間錨點。
        plan = opening_plan([6.0, 6.0, 20.0], transition_seconds=2.5)
        self.assertEqual(plan["transition_start_seconds"], 16.0)
        self.assertEqual(plan["brand_start_seconds"], 18.5)
        self.assertEqual(plan["briefing_start_seconds"], 28.5)

    def test_transition_wired_in_scene_renderer(self):
        source = Path("media/scene_engine/renderer.py").read_text(
            encoding="utf-8")
        for marker in ("pick_opening_transition",
                       "make_opening_transition_clip", "trans_file",
                       "opening_transition"):
            self.assertIn(marker, source, marker)
        rules = Path("scripts/narration_rules.py").read_text(
            encoding="utf-8")
        self.assertIn("OPENING_TRANSITION_RULE", rules)

    def test_transition_fade_extended(self):
        # Mo 2026-12-16 13:27：推鏡淡出 0.4 秒太快，延長約 2 倍。
        self.assertGreaterEqual(TRANSITION_FADE_SECONDS, 0.6)
        self.assertLessEqual(TRANSITION_FADE_SECONDS, 0.9)
        source = Path("media/branding.py").read_text(encoding="utf-8")
        self.assertIn("TRANSITION_FADE_SECONDS", source)
        self.assertNotIn("d=0.4,format", source)

    def test_key_point_writing_rule_wired(self):
        rules = Path("scripts/narration_rules.py").read_text(encoding="utf-8")
        self.assertIn("KEY_POINT_RULE", rules)
        for marker in ("衝突事實", "利害關係", "未解問題", "預告判準"):
            self.assertIn(marker, rules)
        writer = Path("script_writer.py").read_text(encoding="utf-8")
        self.assertIn("KEY_POINT_RULE", writer)


if __name__ == "__main__":
    unittest.main()
