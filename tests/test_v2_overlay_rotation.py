"""GROK BOT v2 技巧接正式管線（2026-12-20）：輪替與繪製驗證。"""
import math
import unittest

from PIL import Image

from media.v2_overlay import V2_TECHNIQUES, apply_v2_overlay_image
from presentation_techniques import (
    LEARNED_TECHNIQUES, choose_overlay_techniques,
    drawable_overlay_techniques)


class TestV2Rotation(unittest.TestCase):
    def test_v2_in_pool_old_kept(self):
        for t in V2_TECHNIQUES:
            self.assertIn(t, LEARNED_TECHNIQUES)
        # 舊技巧只增不刪（抽查各世代）
        for t in ("full_frame_material", "frameless_fullbleed",
                  "number_landing_ritual", "sound_design_hits"):
            self.assertIn(t, LEARNED_TECHNIQUES)

    def test_next_episode_uses_v2_first(self):
        picks = choose_overlay_techniques([], count=3)
        self.assertTrue(all(p.startswith("v2_") for p in picks), picks)

    def test_rotation_covers_all_adjacent_diff(self):
        # overlay 只選可繪 v2 技巧（2026-12-22：非 v2 畫不出卻
        # 記 applied）；非 v2 技巧仍在 LEARNED 盤點、不刪除。
        hist, seen, prev = [], set(), None
        episodes = math.ceil(len(drawable_overlay_techniques()) / 3) + 2
        for _ in range(episodes):
            picks = choose_overlay_techniques(hist, count=3)
            self.assertEqual(len(set(picks)), 3)
            if prev is not None:
                self.assertFalse(set(picks) & prev,
                                 "相鄰集 overlay 不得重複")
            prev = set(picks)
            seen.update(picks)
            hist.append({"combos": [f"{p}/overlay" for p in picks]})
        self.assertEqual(seen, set(drawable_overlay_techniques()))
        # 全池輪替：非 v2 已補可見繪製，不再餓死（池只增不刪）
        self.assertGreaterEqual(len(seen), 46)
        self.assertTrue(any(not t.startswith("v2_") for t in seen))


class TestV2Draw(unittest.TestCase):
    def test_each_technique_draws(self):
        for t in V2_TECHNIQUES:
            img = Image.new("RGB", (1920, 1080), (20, 30, 50))
            out = apply_v2_overlay_image(
                img, t, {"numbers": [{"value": 12}],
                         "slide_title": "恐懼貪婪"})
            diff = sum(1 for a, b in zip(img.getdata(), out.getdata())
                       if a != b)
            self.assertGreater(diff, 500, t)

    def test_unknown_noop_and_card_size(self):
        img = Image.new("RGBA", (828, 386), (0, 0, 0, 0))
        self.assertIs(apply_v2_overlay_image(img, "nope"), img)
        out = apply_v2_overlay_image(
            img, "v2_fear_gauge", {"series": [{"value": 12}]})
        self.assertEqual(out.size, (828, 386))


if __name__ == "__main__":
    unittest.main()
