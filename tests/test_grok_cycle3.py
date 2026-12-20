"""Cycle 2+3 技巧/素材目錄接管線驗證（2026-12-20）。"""
import json, tempfile, unittest
from pathlib import Path
from PIL import Image
from media.v2_overlay import V2_TECHNIQUES, apply_v2_overlay_image
from media.grok_asset_catalog import assert_unique, pick_asset
from presentation_techniques import LEARNED_TECHNIQUES, choose_overlay_techniques

NEW = ("v2_scale_metaphor", "v2_editorial_callout",
       "v2_frontier_curve", "v2_chapter_rail")


class TestCycle3(unittest.TestCase):
    def test_new_in_pool_and_draw(self):
        for t in NEW:
            self.assertIn(t, V2_TECHNIQUES)
            self.assertIn(t, LEARNED_TECHNIQUES)
            img = Image.new("RGB", (1920, 1080), (20, 30, 50))
            out = apply_v2_overlay_image(img, t, {
                "numbers": [{"value": 22.0}, {"value": 1.9}],
                "slide_title": "市值尺度", "chapter": "第一章"})
            diff = sum(1 for a, b in zip(img.getdata(), out.getdata())
                       if a != b)
            self.assertGreater(diff, 500, t)

    def test_next_episode_prefers_unused_v2(self):
        picks = choose_overlay_techniques([], count=3)
        self.assertTrue(all(p.startswith("v2_") for p in picks))

    def test_catalog_unique_and_paused(self):
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "assets"; a.mkdir()
            (a / "ASSET_CATALOG.json").write_text(json.dumps([
                {"path": "assets/broll_ai_concepts/short_squeeze.png"},
                {"path": "assets/book_ep03_long/cover.jpg"},
                {"path": "assets/vtuber_v3_clips/clip01.mp4"}]))
            got = pick_asset(["squeeze"], repo=td)
            self.assertEqual(got["label"], "生成示意")
            self.assertIsNone(
                pick_asset(["squeeze"], used=[got["path"]], repo=td))
            self.assertIsNone(pick_asset(["cover"], repo=td))
            self.assertIsNone(pick_asset(["clip01"], repo=td))
        self.assertEqual(assert_unique(["a", "b"]), 2)
        with self.assertRaises(ValueError):
            assert_unique(["a", "a"])


if __name__ == "__main__":
    unittest.main()
