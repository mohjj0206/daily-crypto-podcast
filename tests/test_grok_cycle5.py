"""Cycle 5 v5 技巧接管線驗證（2026-12-21）。"""
import unittest
from pathlib import Path
from PIL import Image
from media.v2_overlay import V2_TECHNIQUES, apply_v2_overlay_image
from presentation_techniques import LEARNED_TECHNIQUES
NEW=("v2_psychology_gauge","v2_evidence_board","v2_laomo_desk")
class TestCycle5(unittest.TestCase):
    def test_new_in_pool_and_draw(self):
        for t in NEW:
            self.assertIn(t,V2_TECHNIQUES); self.assertIn(t,LEARNED_TECHNIQUES)
            img=Image.new("RGB",(1920,1080),(20,30,50))
            out=apply_v2_overlay_image(img,t,{"numbers":[{"value":13.0,"context_zh":"恐懼貪婪指數","label_zh":"恐懼貪婪指數 13"},{"value":47120,"context_zh":"比特幣價格","label_zh":"47,120 美元"}],"slide_title":"恐懼貪婪","text":"恐懼貪婪指數13，比特幣47,120美元。"})
            self.assertGreater(sum(1 for a,b in zip(img.getdata(),out.getdata()) if a!=b),500,t)
    def test_shorts_builder_adapted(self):
        t=Path("video_engine_v2/build_sol_ep02_shorts.py").read_text()
        self.assertNotIn('"+2Hz"',t); self.assertIn("opt-in",t)
    def test_v5_files_present(self):
        for p in ("video_engine_v2/evolution_templates_v5.py","video_engine_v2/scenes_evolution_v5.html","docs/YOUTUBE_CRAFT_PLAYBOOK.md"):
            self.assertTrue(Path(p).exists(),p)
if __name__=="__main__": unittest.main()
