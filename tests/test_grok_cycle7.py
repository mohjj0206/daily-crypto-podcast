"""Cold wallet 981fc65 techniques in pipeline (2026-12-22)."""
import unittest
from pathlib import Path
from PIL import Image
from media.v2_overlay import V2_TECHNIQUES, apply_v2_overlay_image
from presentation_techniques import LEARNED_TECHNIQUES, drawable_overlay_techniques
NEW=("v2_cw_protection_boundary","v2_cw_address_anatomy","v2_cw_signature_types")
class TestCycle7(unittest.TestCase):
    def test_new_in_pool_and_draw(self):
        for t in NEW:
            self.assertIn(t,V2_TECHNIQUES); self.assertIn(t,LEARNED_TECHNIQUES)
            self.assertIn(t,drawable_overlay_techniques())
            img=Image.new("RGB",(1920,1080),(20,30,50))
            out=apply_v2_overlay_image(img,t,{"numbers":[],"slide_title":"cold wallet"})
            self.assertGreater(sum(1 for a,b in zip(img.getdata(),out.getdata()) if a!=b),500,t)
    def test_assets_and_manual_workflow(self):
        for p in ("video_engine_v2/build_cold_wallet_deep_dive.py","video_engine_v2/build_cold_wallet_shorts.py","video_engine_v2/cold_wallet_visuals.py","assets/cold_wallet_deep_dive/cw_myth_vault.jpg"):
            self.assertTrue(Path(p).exists(),p)
        wf=Path(".github/workflows/grokbot-cold-wallet-deep-dive.yml").read_text()
        self.assertIn("workflow_dispatch",wf); self.assertNotIn("push:",wf)
        from media.grok_asset_catalog import GENERATED_DIRS
        self.assertIn("cold_wallet_deep_dive",GENERATED_DIRS)
if __name__=="__main__": unittest.main()
