import json, unittest
from pathlib import Path
class TestEp10(unittest.TestCase):
    def test_script_and_assets(self):
        d=json.loads(Path("video_engine_v2/beginner_ep10_script.json").read_text(encoding="utf-8"))
        beats=d["beats"]; self.assertEqual(len(beats),68); self.assertEqual(d["hook_beats"],2)
        photos=[b["photo"] for b in beats if b.get("photo")]
        self.assertEqual(len(photos),14); self.assertEqual(len(set(photos)),14)
        for p in photos:
            f=Path("assets")/p
            self.assertTrue(f.is_file(),p); self.assertGreater(f.stat().st_size,20000,p)
        text=json.dumps(d,ensure_ascii=False)
        for bad in ("下一堂","已遮蔽","3.60","實拍"):
            self.assertNotIn(bad,text)
        for kw in ("Kiln","0.1","32","2.64","會變動","私鑰在手","沒有原生質押","LBTC","covered call",
                   "財產交易所得","不是推薦","2026-12-23","slashing"):
            self.assertIn(kw,text)
        self.assertGreaterEqual(text.count("訂閱"),3)
        variants={b.get("variant") for b in beats if b["shot_type"]=="info_card"}
        self.assertTrue({"flow","danger","compare","bignumber","rows"} <= variants, variants)
        # adjacent shot types rotate (no long same-type runs except laomo/checklist blocks)
        types=[b["shot_type"] for b in beats]
        for i in range(len(types)-2):
            if i>=3 and types[i] not in ("laomo_desk","checklist","info_card"):
                self.assertFalse(types[i]==types[i+1]==types[i+2], (i,types[i]))
        # info_card 版型真輪替：相鄰不同 variant 為主，不得三連同 variant
        vs=[b.get("variant") for b in beats if b["shot_type"]=="info_card"]
        for i in range(len(vs)-2):
            self.assertFalse(vs[i]==vs[i+1]==vs[i+2], (i,vs[i]))
    def test_workflows_manual_only_unlisted(self):
        for f in ("beginner_ep10_render.yml","beginner_ep10_upload_v2.yml","beginner_ep10_capture.yml"):
            wf=Path(".github/workflows",f).read_text()
            self.assertIn("workflow_dispatch",wf); self.assertNotIn("\n  push:",wf)
        up=Path(".github/workflows/beginner_ep10_upload_v2.yml").read_text()
        self.assertIn("YT_PRIVACY_STATUS: unlisted",up)
        self.assertNotIn("playlist",up.lower())
    def test_builder_rules(self):
        src=Path("video_engine_v2/build_beginner_ep10_main.py").read_text()
        self.assertIn("AZURE_SPEECH_KEY",src); self.assertNotIn("zh-CN-",src)
        self.assertIn("beginner_course_branding",src)
        self.assertIn('build_narration_subtitle_pages(b["tts"]',src)
        self.assertEqual(src.count('"+8%"'),3)
        self.assertIn("zh-TW-HsiaoChenNeural",src); self.assertIn("zh-TW-YunJheNeural",src)
    def test_claim_gate_ep10(self):
        import subprocess, sys
        r=subprocess.run([sys.executable,"scripts/claim_screenshot_gate.py","beginner_btc_10"],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertIn("14 處官方截圖宣稱",r.stdout)
        desc=Path("video_engine_v2/beginner_ep10_description.txt").read_text(encoding="utf-8")
        self.assertNotIn("下一堂",desc); self.assertNotIn("已遮蔽",desc); self.assertNotIn("3.60",desc)
    def test_callout_boxes_aligned(self):
        d=json.loads(Path("video_engine_v2/beginner_ep10_script.json").read_text(encoding="utf-8"))
        for b in d["beats"]:
            if b["shot_type"]=="ui_callout":
                x1,y1,x2,y2=b["callout_box"]
                self.assertLess((x2-x1)*(y2-y1),0.85,b["id"])
                self.assertTrue(any(x in b["source_url"] for x in
                    ("coolwallet.io","ethereum.org","mof.gov.tw","165.npa.gov.tw")),b["id"])
if __name__=="__main__": unittest.main()
