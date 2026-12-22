import json, unittest
from pathlib import Path
class TestEp05(unittest.TestCase):
    def test_script_and_assets(self):
        d=json.loads(Path("video_engine_v2/beginner_ep05_script.json").read_text(encoding="utf-8"))
        beats=d["beats"]; self.assertEqual(len(beats),66); self.assertEqual(d["hook_beats"],2)
        photos=[b["photo"] for b in beats if b.get("photo")]
        self.assertEqual(len(photos),15); self.assertEqual(len(set(photos)),15)
        for p in photos: self.assertTrue((Path("assets")/p).is_file(),p)
        text=json.dumps(d,ensure_ascii=False)
        self.assertNotIn("下一堂",text)
    def test_workflows_manual_only(self):
        for f in ("beginner_ep05_render.yml","beginner_ep05_upload_v2.yml"):
            wf=Path(".github/workflows",f).read_text()
            self.assertIn("workflow_dispatch",wf); self.assertNotIn("\n  push:",wf)
        up=Path(".github/workflows/beginner_ep05_upload_v2.yml").read_text()
        self.assertIn("YT_PRIVACY_STATUS: unlisted",up)
    def test_builder_rules(self):
        src=Path("video_engine_v2/build_beginner_ep05_main.py").read_text()
        self.assertIn("AZURE_SPEECH_KEY",src); self.assertNotIn("zh-CN-",src)
        self.assertNotIn("asetrate",src)

    def test_claim_gate_ep05_and_referral_digits_only(self):
        import re, subprocess, sys
        r=subprocess.run([sys.executable,"scripts/claim_screenshot_gate.py","beginner_btc_05"],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertIn("15 處官方範例圖宣稱",r.stdout)
        d=json.loads(Path("video_engine_v2/beginner_ep05_script.json").read_text(encoding="utf-8"))
        for b in d["beats"]:
            self.assertNotRegex(b.get("photo") or "",r"(?i)max|referral|invite|qr")
            if b.get("code"):
                self.assertRegex(b["code"],r"^[A-Za-z0-9]+$")
                self.assertFalse(b.get("photo"))
        desc=Path("video_engine_v2/beginner_ep05_description.txt").read_text(encoding="utf-8")
        self.assertNotRegex(desc,r"(?i)okx\.com/(join|invite|referral)|qr\s*code")
    def test_strict_evidence_wiring(self):
        render=Path(".github/workflows/beginner_ep05_render.yml").read_text()
        self.assertIn("claim_screenshot_gate.py beginner_btc_05",render)
        self.assertIn("strict_review_evidence_beginner_ep05.json",render)
        up=Path(".github/workflows/beginner_ep05_upload_v2.yml").read_text()
        self.assertIn("beginner_ep05_strict_evidence.json",up)
        self.assertIn("evidence_reasons",up)
        builder=Path("video_engine_v2/build_beginner_ep05_main.py").read_text()
        self.assertIn("strict_review_evidence_beginner_ep05.json",builder)
    def test_subtitle_is_narration_not_keypoint(self):
        src=Path("video_engine_v2/build_beginner_ep05_main.py").read_text()
        self.assertIn('build_narration_subtitle_pages(b["tts"]',src)
        self.assertNotIn('build_subtitle_pages(b["display_sub"]',src)
    def test_callout_boxes_aligned_not_whole_image(self):
        d=json.loads(Path("video_engine_v2/beginner_ep05_script.json").read_text(encoding="utf-8"))
        for b in d["beats"]:
            if b["shot_type"]=="ui_callout":
                x1,y1,x2,y2=b["callout_box"]
                self.assertLess((x2-x1)*(y2-y1),0.85,b["id"])
if __name__=="__main__": unittest.main()
