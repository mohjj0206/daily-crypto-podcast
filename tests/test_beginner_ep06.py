import json, unittest
from pathlib import Path
class TestEp06(unittest.TestCase):
    def test_script_and_assets(self):
        d=json.loads(Path("video_engine_v2/beginner_ep06_script.json").read_text(encoding="utf-8"))
        beats=d["beats"]; self.assertEqual(len(beats),66); self.assertEqual(d["hook_beats"],2)
        photos=[b["photo"] for b in beats if b.get("photo")]
        self.assertEqual(len(photos),5); self.assertEqual(len(set(photos)),5)
        for p in photos:
            f=Path("assets")/p
            self.assertTrue(f.is_file(),p); self.assertGreater(f.stat().st_size,20000,p)
        text=json.dumps(d,ensure_ascii=False)
        self.assertNotIn("下一堂",text); self.assertNotIn("官方範例圖",text)
        # fees / traps / subscribe CTA x3
        for kw in ("0.02","TRC20","BEP20","Avalanche","USDT0","6 USDT","0.018"):
            self.assertIn(kw,text)
        self.assertGreaterEqual(text.count("訂閱"),3)
    def test_workflows_manual_only(self):
        for f in ("beginner_ep06_render.yml","beginner_ep06_upload_v2.yml"):
            wf=Path(".github/workflows",f).read_text()
            self.assertIn("workflow_dispatch",wf); self.assertNotIn("\n  push:",wf)
        up=Path(".github/workflows/beginner_ep06_upload_v2.yml").read_text()
        self.assertIn("YT_PRIVACY_STATUS: unlisted",up)
    def test_builder_rules(self):
        src=Path("video_engine_v2/build_beginner_ep06_main.py").read_text()
        self.assertIn("AZURE_SPEECH_KEY",src); self.assertNotIn("zh-CN-",src)
        self.assertNotIn("asetrate",src); self.assertNotIn("ep05",src)
    def test_claim_gate_ep06_real_photos(self):
        import subprocess, sys
        r=subprocess.run([sys.executable,"scripts/claim_screenshot_gate.py","beginner_btc_06"],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertIn("5 處實拍畫面宣稱",r.stdout)
        desc=Path("video_engine_v2/beginner_ep06_description.txt").read_text(encoding="utf-8")
        self.assertNotIn("官方範例圖",desc); self.assertNotIn("下一堂",desc)
        self.assertIn("MAX App實拍畫面（敏感資訊已遮蔽）",desc)
    def test_strict_evidence_wiring(self):
        render=Path(".github/workflows/beginner_ep06_render.yml").read_text()
        self.assertIn("claim_screenshot_gate.py beginner_btc_06",render)
        self.assertIn("strict_review_evidence_beginner_ep06.json",render)
        up=Path(".github/workflows/beginner_ep06_upload_v2.yml").read_text()
        self.assertIn("beginner_ep06_strict_evidence.json",up)
        self.assertIn("evidence_reasons",up)
        builder=Path("video_engine_v2/build_beginner_ep06_main.py").read_text()
        self.assertIn("strict_review_evidence_beginner_ep06.json",builder)
    def test_subtitle_is_narration_not_keypoint(self):
        src=Path("video_engine_v2/build_beginner_ep06_main.py").read_text()
        self.assertIn('build_narration_subtitle_pages(b["tts"]',src)
        self.assertNotIn('build_subtitle_pages(b["display_sub"]',src)
    def test_callout_boxes_aligned_not_whole_image(self):
        d=json.loads(Path("video_engine_v2/beginner_ep06_script.json").read_text(encoding="utf-8"))
        for b in d["beats"]:
            if b["shot_type"]=="ui_callout":
                x1,y1,x2,y2=b["callout_box"]
                self.assertLess((x2-x1)*(y2-y1),0.85,b["id"])
if __name__=="__main__": unittest.main()
