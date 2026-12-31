import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.narration_rules import check_bottom_series_tone

class TestBottomSeriesTone(unittest.TestCase):
    def test_repeated_disclaimer_blocked(self):
        r = check_bottom_series_tone("我們不喊單。數據翻正。再次強調不喊單。")
        self.assertFalse(r["ok"])
    def test_price_prediction_blocked(self):
        for t in ("目標價上看 80000。", "比特幣會漲到十萬。", "下一站 60000。"):
            self.assertFalse(check_bottom_series_tone(t)["ok"], t)
    def test_objective_trend_passes(self):
        t = ("恐懼指數19，比特幣站回成本線，週漲幅轉正。"
             "訊號兌現三顆，短期拉回風險看資金費率。"
             "以上是客觀數據判斷，非投資建議，量力而為。")
        self.assertTrue(check_bottom_series_tone(t)["ok"])
    def test_builder_wired(self):
        src = (Path(__file__).resolve().parents[1]
               / "scripts/build_bottom_long_episode.py").read_text("utf-8")
        self.assertIn("check_bottom_series_tone", src)
        self.assertIn("底部系列定調擋下", src)

if __name__ == "__main__":
    unittest.main()
