"""Cycle 6 v6 技巧接管線驗證（2026-12-21）。"""
import unittest
from pathlib import Path
from PIL import Image
from media.v2_overlay import V2_TECHNIQUES, apply_v2_overlay_image
from presentation_techniques import LEARNED_TECHNIQUES
NEW=("v2_hidden_mechanism","v2_timeline_domino")
class TestCycle6(unittest.TestCase):
    def test_new_in_pool_and_draw(self):
        for t in NEW:
            self.assertIn(t,V2_TECHNIQUES); self.assertIn(t,LEARNED_TECHNIQUES)
            img=Image.new("RGB",(1920,1080),(20,30,50))
            out=apply_v2_overlay_image(img,t,{"numbers":[{"value":-18.4,"label":"2018"},{"value":42.0,"label":"2022"},{"value":74.0,"label":"2025"},{"value":1.0,"label":"2026"}],"slide_title":"底層機制"})
            self.assertGreater(sum(1 for a,b in zip(img.getdata(),out.getdata()) if a!=b),500,t)
    def test_stabilizer_and_assets_present(self):
        for p in ("video_engine_v2/vtuber_stabilizer.py","video_engine_v2/evolution_templates_v6.py","video_engine_v2/scenes_evolution_v6.html","assets/evolution_c6/c6_liquidity_dam_3d.jpg","assets/vtuber_speaker_bound_clips/stabilized/cat_solo_emphasize_stab.mp4"):
            self.assertTrue(Path(p).exists(),p)
    def test_catalog_labels(self):
        from media.grok_asset_catalog import GENERATED_DIRS, HOST_CLIP_DIRS
        self.assertIn("evolution_c6",GENERATED_DIRS)
        self.assertTrue(any(d in "assets/vtuber_speaker_bound_clips/stabilized/x.mp4" for d in HOST_CLIP_DIRS))
if __name__=="__main__": unittest.main()
