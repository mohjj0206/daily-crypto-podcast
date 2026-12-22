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
if __name__=="__main__": unittest.main()
