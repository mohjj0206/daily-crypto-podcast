"""Cycle 4 技巧/說故事/素材目錄接管線驗證（2026-12-21）。"""
import json, tempfile, unittest
from pathlib import Path
from PIL import Image
from media.v2_overlay import V2_TECHNIQUES, apply_v2_overlay_image
from media.grok_asset_catalog import pick_asset
from media.storytelling_resonance import storytelling_qa
from presentation_techniques import LEARNED_TECHNIQUES

NEW = ("v2_sol_chapter_divider", "v2_sol_quote_card",
       "v2_sol_cycle_chart", "v2_sol_etf_flows", "v2_sol_timeline")

class TestCycle4(unittest.TestCase):
    def test_new_in_pool_and_draw(self):
        for t in NEW:
            self.assertIn(t, V2_TECHNIQUES); self.assertIn(t, LEARNED_TECHNIQUES)
            img = Image.new("RGB", (1920, 1080), (20, 30, 50))
            out = apply_v2_overlay_image(img, t, {
                "numbers": [{"value": 600.0}, {"value": -120.0}],
                "slide_title": "Solana ETF 流向", "chapter": "第一章"})
            diff = sum(1 for a, b in zip(img.getdata(), out.getdata()) if a != b)
            self.assertGreater(diff, 500, t)
    def test_storytelling_qa(self):
        qa = storytelling_qa("你有沒有這種感覺？會怕很正常，就像日常存錢。換個角度看，風險要謹慎，不是投資建議。")
        self.assertTrue(all(qa[k] for k in qa if k != "rules"))
        self.assertEqual(len(qa["rules"]), 10)
    def test_catalog_mci30_optin_sol_generated(self):
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "assets"; a.mkdir()
            (a / "ASSET_CATALOG.json").write_text(json.dumps([
                {"path": "assets/mci30_vtuber_clips/dual_cat_talks_roast_mci30.mp4"},
                {"path": "assets/sol_ep02_long/sol_poh_clock.jpg"}]))
            self.assertIsNone(pick_asset(["roast"], repo=td))
            self.assertIsNotNone(pick_asset(["roast"], repo=td, allow_host_clips=True))
            self.assertEqual(pick_asset(["poh"], repo=td)["label"], "生成示意")

if __name__ == "__main__":
    unittest.main()
