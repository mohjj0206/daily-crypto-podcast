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
        self.assertEqual(plan["pitch"], 0.86)  # Mo 2026-12-17 再調高一檔
        self.assertIn("pitch=0.86", seg.voice_chain(plan["pitch"]))
        self.assertIn("pan=stereo|c0=c0|c1=c0", seg.voice_chain(0.86))


class GestureScheduleTest(unittest.TestCase):
    """Mo 2026-12-17：滑手機只在切卡瞬間短暫出現，不整句低頭重複。"""

    def _timeline(self):
        # 兩句長台詞（每句 4 塊、每塊 6 秒）+ 結尾句；第二句切卡
        tl, t = [], 0.0
        for li, card in enumerate([0, 1, 1]):
            nch = 4 if li < 2 else 1
            for j in range(nch):
                entry = {"text": f"句{li}塊{j}", "card": card,
                         "card_switch": li == 1 and j == 0,
                         "chunk_index": j, "chunk_count": nch,
                         "is_last_chunk": j == nch - 1,
                         "pause_after": 0.35, "gesture": "tap_phone"}
                tl.append((t, t + 6.0, entry)); t += 6.05
        return tl

    def test_tap_phone_brief_only_at_switch(self):
        segs = seg.gesture_schedule(self._timeline())
        taps = [(a, b) for a, b, g, _ in segs if g == "tap_phone"]
        self.assertEqual(len(taps), 1)
        self.assertLessEqual(taps[0][1] - taps[0][0],
                             seg.TAP_PHONE_MAX_SECONDS + 0.01)

    def test_tap_phone_at_most_twice_despite_many_switches(self):
        # Mo 2026-12-17：螢幕切換快不代表每次都滑手機，整段最多 2 次
        tl, t = [], 0.0
        for li in range(7):
            for j in range(4):
                tl.append((t, t + 6.0,
                           {"text": "x", "card": li,
                            "card_switch": li > 0 and j == 0,
                            "chunk_index": j, "chunk_count": 4,
                            "is_last_chunk": j == 3,
                            "pause_after": 0.35, "gesture": "tap_phone"}))
                t += 6.05
        segs = seg.gesture_schedule(tl)
        taps = [(a, b) for a, b, g, _ in segs if g == "tap_phone"]
        self.assertLessEqual(len(taps), seg.TAP_PHONE_MAX_COUNT)
        total = segs[-1][1] - segs[0][0]
        tap_s = sum(b - a for a, b in taps)
        self.assertLessEqual(tap_s / total, seg.TAP_PHONE_MAX_RATIO)
        face_s = sum(b - a for a, b, g, _ in segs if g != "tap_phone")
        self.assertGreaterEqual(face_s / total, seg.FACE_TALK_MIN_RATIO)

    def test_no_consecutive_repeat_and_capped(self):
        segs = seg.gesture_schedule(self._timeline())
        talk = [g for _, _, g, _ in segs if g != "settle"]
        for a, b in zip(talk, talk[1:]):
            self.assertNotEqual(a, b)
        for a, b, g, _ in segs:
            if g != "settle":
                self.assertLessEqual(b - a, seg.GESTURE_MAX_SECONDS + 0.06)

    def test_talk_faces_camera_and_ending_settle(self):
        segs = seg.gesture_schedule(self._timeline())
        for _, _, g, _ in segs:
            self.assertNotIn(g, ("nod", "think_down"))
        self.assertEqual(segs[-1][2], "settle")
        # settle 不得長到循環片段（低頭畫面），上限 1.9s
        for a, b, g, _ in segs:
            if g == "settle":
                self.assertLessEqual(b - a, 1.9)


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
