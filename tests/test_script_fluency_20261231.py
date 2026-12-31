import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.narration_rules import check_script_fluency
from scripts.quality_gate import quality_gate_reasons, REQUIRED_CHECKS

class TestScriptFluency(unittest.TestCase):
    def test_slogan_repeat_blocked(self):
        # Mo 2026-12-31 底部訊號片教訓：口號/不喊單反覆出現
        text = "底部區往上，訊號兌現中，不喊單。" * 5
        r = check_script_fluency(text, verdict="底部區往上，訊號兌現中，不喊單")
        self.assertFalse(r["ok"])
    def test_clean_script_passes(self):
        text = ("恐懼指數19，比特幣站回成本線。成本線翻正是兌現證據，"
                "情緒還冷代表還沒走完。量力分批，風險自己承擔。"
                "記住，底部區往上，訊號兌現中。")
        self.assertTrue(check_script_fluency(
            text, verdict="底部區往上，訊號兌現中")["ok"])
    def test_filler_and_dup_blocked(self):
        r = check_script_fluency("其實這個這個就是說，其實我們我們都懂。")
        self.assertFalse(r["ok"])
    def test_long_sentence_blocked(self):
        r = check_script_fluency("比特幣" * 30 + "。")
        self.assertFalse(r["ok"])
    def test_quality_gate_requires_fluency(self):
        self.assertIn("script_fluency", REQUIRED_CHECKS)
        ev = {"self_score": 95, "line": "bottom_long",
              "checks": {k: True for k in REQUIRED_CHECKS if k != "script_fluency"}}
        self.assertTrue(quality_gate_reasons(ev))
        ev["checks"]["script_fluency"] = True
        self.assertEqual(quality_gate_reasons(ev), [])
    def test_bottom_builder_wired(self):
        src = (Path(__file__).resolve().parents[1]
               / "scripts/build_bottom_long_episode.py").read_text("utf-8")
        self.assertIn("check_script_fluency", src)
        self.assertIn("劇本通順自檢擋下", src)

if __name__ == "__main__":
    unittest.main()
