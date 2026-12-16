"""老莫段產生器 + 日報組裝器純邏輯測試（不需 ffmpeg/PIL/numpy）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import assemble_daily_laomo as asm
import build_laomo_segment as seg


def spec(lines, cards=None, outfit="grey"):
    return {"outfit": outfit, "lines": lines,
            "screen_cards": cards or [{"title": "t", "lines": ["a"]},
                                      {"title": "u", "lines": ["b"]}]}


class NormalizeSpecTest(unittest.TestCase):
    def test_tap_phone_only_on_card_switch(self):
        plan = seg.normalize_spec(spec([
            {"text": "一", "card": 0, "gesture": "tap_phone"},
            {"text": "二", "card": 1, "gesture": "tap_phone"},
            {"text": "三下次見", "card": 1},
        ]))
        self.assertEqual(plan["lines"][0]["gesture"], "nod")
        self.assertEqual(plan["lines"][1]["gesture"], "tap_phone")
        self.assertTrue(plan["lines"][1]["card_switch"])

    def test_default_gesture_taps_on_switch(self):
        plan = seg.normalize_spec(spec([
            {"text": "一", "card": 0},
            {"text": "二", "card": 1},
            {"text": "三下次見", "card": 1},
        ]))
        self.assertEqual(plan["lines"][1]["gesture"], "tap_phone")

    def test_last_line_faces_camera(self):
        plan = seg.normalize_spec(spec([
            {"text": "一", "card": 0, "gesture": "open_hands"},
            {"text": "我是老莫，我們下次見。", "card": 1,
             "gesture": "think_down"},
        ]))
        self.assertIn(plan["lines"][-1]["gesture"], seg.FACE_CAMERA_GESTURES)

    def test_pause_capped(self):
        plan = seg.normalize_spec(spec([
            {"text": "一", "card": 0, "pause_after": 2.5},
            {"text": "二下次見", "card": 1, "pause_after": 0.01},
        ]))
        self.assertLessEqual(plan["lines"][0]["pause_after"], seg.PAUSE_MAX)
        self.assertGreaterEqual(plan["lines"][1]["pause_after"], 0.15)

    def test_unknown_gesture_rejected(self):
        with self.assertRaises(ValueError):
            seg.normalize_spec(spec([{"text": "一", "gesture": "lean_back"}]))

    def test_card_out_of_range_rejected(self):
        with self.assertRaises(ValueError):
            seg.normalize_spec(spec([{"text": "一", "card": 9}]))

    def test_outfit_same_episode(self):
        for gesture in seg.GESTURES:
            self.assertEqual(seg.gesture_clip(gesture, "grey")[3], "grey")
            self.assertEqual(seg.gesture_clip(gesture, "hoodie")[3], "hoodie")

    def test_unused_screen_card_rejected(self):
        # lines 純字串無 card 全歸 card 0、其餘卡永不上屏
        # （2026-12-16 晚間日報 v1 電視卡不切換）必須 raise。
        with self.assertRaises(ValueError):
            seg.normalize_spec(spec(["一", "二", "三下次見"]))

    def test_pitch_default_lower(self):
        plan = seg.normalize_spec(spec(
            [{"text": "一", "card": 0}, {"text": "下次見", "card": 1}]))
        self.assertEqual(plan["pitch"], 0.78)  # Mo 2026-12-16 23:09 調高清晰
        self.assertIn("pitch=0.78", seg.voice_chain(plan["pitch"]))
        self.assertIn("pan=stereo|c0=c0|c1=c0", seg.voice_chain(0.78))


class SubtitleChunkTest(unittest.TestCase):
    def test_single_line_chunks(self):
        text = "交易所儲備三十天降九趴，幣去冷錢包冷靜了，這是籌碼換手不是資金出逃。"
        chunks = seg.subtitle_chunks(text)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= seg.SUBTITLE_MAX_CHARS for c in chunks))
        self.assertEqual("".join(chunks), text)

    def test_short_text_one_chunk(self):
        self.assertEqual(seg.subtitle_chunks("我是老莫。"), ["我是老莫。"])


class AssembleMathTest(unittest.TestCase):
    def test_split_points(self):
        self.assertEqual(asm.split_points(600.0, 12.0), (588.0, 588.0))

    def test_split_too_short(self):
        with self.assertRaises(ValueError):
            asm.split_points(15.0, 12.0)

    def test_xfade_offsets(self):
        off1, off2, _ = asm.xfade_offsets(588.0, 90.0, 0.6)
        self.assertAlmostEqual(off1, 587.4)
        self.assertAlmostEqual(off2, 676.8)


if __name__ == "__main__":
    unittest.main()
