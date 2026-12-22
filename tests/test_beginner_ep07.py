import json, unittest
from pathlib import Path
class TestEp07(unittest.TestCase):
    def test_script_and_assets(self):
        d=json.loads(Path("video_engine_v2/beginner_ep07_script.json").read_text(encoding="utf-8"))
        beats=d["beats"]; self.assertEqual(len(beats),69); self.assertEqual(d["hook_beats"],2)
        photos=[b["photo"] for b in beats if b.get("photo")]
        self.assertEqual(len(photos),11); self.assertEqual(len(set(photos)),11)
        for p in photos:
            f=Path("assets")/p
            self.assertTrue(f.is_file(),p); self.assertGreater(f.stat().st_size,20000,p)
        text=json.dumps(d,ensure_ascii=False)
        self.assertNotIn("下一堂",text); self.assertNotIn("實拍",text)
        for kw in ("0.08","0.10","限價","市價","劃轉","交易帳戶","0.00001","槓桿"):
            self.assertIn(kw,text)
        self.assertGreaterEqual(text.count("訂閱"),3)
        # technique rotation variants present
        variants={b.get("variant") for b in beats if b["shot_type"]=="info_card"}
        self.assertTrue({"flow","danger","compare","bignumber"} <= variants, variants)
    def test_workflows_manual_only_unlisted(self):
        for f in ("beginner_ep07_render.yml","beginner_ep07_upload_v2.yml","beginner_ep07_capture.yml"):
            wf=Path(".github/workflows",f).read_text()
            self.assertIn("workflow_dispatch",wf); self.assertNotIn("\n  push:",wf)
        up=Path(".github/workflows/beginner_ep07_upload_v2.yml").read_text()
        self.assertIn("YT_PRIVACY_STATUS: unlisted",up)
        self.assertNotIn("public",up.split("YT_PRIVACY_STATUS")[1].split("\n")[0])
    def test_builder_rules(self):
        src=Path("video_engine_v2/build_beginner_ep07_main.py").read_text()
        self.assertIn("AZURE_SPEECH_KEY",src); self.assertNotIn("zh-CN-",src)
        self.assertNotIn("asetrate",src); self.assertNotIn("ep06",src); self.assertNotIn("ep05",src)
        self.assertIn("beginner_course_branding",src)  # fixed beginner intro/outro
        self.assertNotIn("short_outro",src.replace("NEVER short_outro_frame.png",""))
    def test_claim_gate_ep07_official(self):
        import subprocess, sys
        r=subprocess.run([sys.executable,"scripts/claim_screenshot_gate.py","beginner_btc_07"],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertIn("11 處官方真實截圖宣稱",r.stdout)
        desc=Path("video_engine_v2/beginner_ep07_description.txt").read_text(encoding="utf-8")
        self.assertNotIn("下一堂",desc); self.assertNotIn("實拍",desc)
        self.assertIn("真實截圖",desc)
    def test_strict_evidence_wiring(self):
        render=Path(".github/workflows/beginner_ep07_render.yml").read_text()
        self.assertIn("claim_screenshot_gate.py beginner_btc_07",render)
        self.assertIn("strict_review_evidence_beginner_ep07.json",render)
        up=Path(".github/workflows/beginner_ep07_upload_v2.yml").read_text()
        self.assertIn("beginner_ep07_strict_evidence.json",up)
        self.assertIn("evidence_reasons",up)
    def test_subtitle_is_narration_not_keypoint(self):
        src=Path("video_engine_v2/build_beginner_ep07_main.py").read_text()
        self.assertIn('build_narration_subtitle_pages(b["tts"]',src)
        self.assertNotIn('build_subtitle_pages(b["display_sub"]',src)
    def test_callout_boxes_aligned_not_whole_image(self):
        d=json.loads(Path("video_engine_v2/beginner_ep07_script.json").read_text(encoding="utf-8"))
        for b in d["beats"]:
            if b["shot_type"]=="ui_callout":
                x1,y1,x2,y2=b["callout_box"]
                self.assertLess((x2-x1)*(y2-y1),0.85,b["id"])
                self.assertIn("okx.com",b["source_url"],b["id"])
if __name__=="__main__": unittest.main()
