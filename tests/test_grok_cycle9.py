"""Cycle8 4f78787 + beginner EP04 transplant (2026-12-22)."""
import unittest
from pathlib import Path
from PIL import Image
from media.v2_overlay import V2_TECHNIQUES, apply_v2_overlay_image
from presentation_techniques import LEARNED_TECHNIQUES, drawable_overlay_techniques
NEW=("v2_expectation_flip","v2_stablecoin_ebb_tide")
class TestCycle9(unittest.TestCase):
    def test_new_in_pool_and_draw(self):
        for t in NEW:
            self.assertIn(t,V2_TECHNIQUES); self.assertIn(t,LEARNED_TECHNIQUES)
            self.assertIn(t,drawable_overlay_techniques())
            img=Image.new("RGB",(1920,1080),(20,30,50))
            out=apply_v2_overlay_image(img,t,{"numbers":[{"value":47120,"context_zh":"比特幣價格","label_zh":"47,120 美元"},{"value":10,"context_zh":"恐懼貪婪指數","label_zh":"恐懼貪婪指數 10"}],"slide_title":"market","text":"比特幣47,120美元，恐懼貪婪指數10。"})
            self.assertGreater(sum(1 for a,b in zip(img.getdata(),out.getdata()) if a!=b),500,t)
    def test_ep04_assets_and_manual_workflow(self):
        for p in ("video_engine_v2/build_beginner_ep04_main.py","video_engine_v2/build_beginner_ep04_shorts.py","video_engine_v2/beginner_ep04_visuals.py","video_engine_v2/channel_branding.py","video_engine_v2/evolution_templates_v8.py","assets/beginner_ep04/max_ui_wallet_twd_deposit.png","assets/thumbnails/beginner_ep04_thumbnail.jpg"):
            self.assertTrue(Path(p).exists(),p)
        wf=Path(".github/workflows/grokbot_beginner_btc_ep04.yml").read_text()
        self.assertIn("workflow_dispatch",wf); self.assertNotIn("push:",wf)
        src=Path("video_engine_v2/build_beginner_ep04_main.py").read_text()
        self.assertNotIn("asetrate",src); self.assertNotIn("zh-CN-",src)
if __name__=="__main__": unittest.main()
