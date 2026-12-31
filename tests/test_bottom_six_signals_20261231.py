import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.narration_rules import (check_bottom_six_signals,
    check_bottom_broll_match, BOTTOM_PLAYLIST_TITLE)
GOOD=("六顆亮三顆：BTC回撤仍深、恐懼指數19、ETH MVRV 0.834還亮；"
      "BTC成本線已站回、BTC MVRV Z翻正、BTC NUPL轉正，上一集全亮。")
class T(unittest.TestCase):
    def test_good(self): self.assertTrue(check_bottom_six_signals(GOOD)["ok"])
    def test_substitute_blocked(self):
        self.assertFalse(check_bottom_six_signals(GOOD+"週期分數")["ok"])
    def test_old_film_blocked(self):
        self.assertFalse(check_bottom_six_signals(GOOD+"舊片")["ok"])
    def test_missing_blocked(self):
        self.assertFalse(check_bottom_six_signals("恐懼指數19")["ok"])
    def test_broll(self):
        ok=[{"visual":"broll","broll_query":"panic selling market crash"},
             {"visual":"broll","broll_query":"ledger cost accounting"}]
        self.assertTrue(check_bottom_broll_match(ok)["ok"])
        self.assertFalse(check_bottom_broll_match([{"visual":"broll"}])["ok"])
        self.assertFalse(check_bottom_broll_match(
            [{"visual":"broll","broll_query":"phone office city"}])["ok"])
        self.assertFalse(check_bottom_broll_match(ok+[ok[0]])["ok"])
    def test_playlist_and_builder(self):
        self.assertEqual(BOTTOM_PLAYLIST_TITLE,"比特幣技術分析")
        src=(Path(__file__).resolve().parents[1]/"scripts/build_bottom_long_episode.py").read_text("utf-8")
        for k in ("check_bottom_six_signals","check_bottom_broll_match","比特幣技術分析"):
            self.assertIn(k,src)
if __name__=="__main__": unittest.main()
