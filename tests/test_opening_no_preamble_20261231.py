"""開頭不鋪陳閘門回歸測試（Mo 2026-12-31，全部影片）。"""
import unittest
from pathlib import Path

from scripts.narration_rules import (
    OPENING_NO_PREAMBLE_RULE, check_opening_no_preamble)
from scripts.quality_gate import REQUIRED_CHECKS, quality_gate_reasons


class OpeningNoPreambleTests(unittest.TestCase):
    def test_situation_opening_passes(self):
        r = check_opening_no_preamble(
            "你手機收到積分到期信，點下去錢就沒了。這封信是假的。",
            "積分到期是詐騙嗎")
        self.assertTrue(r["ok"], r)

    def test_preamble_blocked(self):
        r = check_opening_no_preamble(
            "今天要聊比特幣為什麼會跌，先來了解一下背景。",
            "比特幣跌破5萬")
        self.assertFalse(r["ok"])
        self.assertTrue(any("鋪陳" in x for x in r["reasons"]))

    def test_definition_first_blocked(self):
        r = check_opening_no_preamble(
            "比特幣是一種去中心化的數位貨幣。", "比特幣是什麼")
        self.assertFalse(r["ok"])

    def test_definition_after_situation_ok(self):
        r = check_opening_no_preamble(
            "你收到積分信別點。這是一種常見詐騙手法。", "積分到期是詐騙嗎")
        self.assertTrue(r["ok"], r)

    def test_title_number_must_redeem_in_opening(self):
        r = check_opening_no_preamble(
            "你手上的幣還守得住嗎？先看市場氣氛。", "空單爆3.5億")
        self.assertFalse(r["ok"])
        r2 = check_opening_no_preamble(
            "開空單被抬走，3.5億保證金歸零。", "空單爆3.5億",
            is_shorts=True)
        self.assertTrue(r2["ok"], r2)

    def test_quality_gate_requires_opening_check(self):
        self.assertIn("opening_no_preamble", REQUIRED_CHECKS)
        checks = {k: True for k in REQUIRED_CHECKS}
        del checks["opening_no_preamble"]
        reasons = quality_gate_reasons(
            {"self_score": 90, "line": "shorts", "checks": checks})
        self.assertTrue(any("opening_no_preamble" in x for x in reasons))

    def test_all_lines_wired(self):
        wiring = {
            "script_writer.py": "check_opening_no_preamble",
            "video_engine_v2/build_shorts_grok.py": "check_opening_no_preamble",
            "scripts/build_anti_scam_episode.py": "check_opening_no_preamble",
            "scripts/bitdog_pipeline.py": "check_opening_no_preamble",
            "scripts/book_deep_dive.py": "check_opening_no_preamble",
            "scripts/erchuang_scaffold.py": "check_opening_no_preamble",
        }
        for path, marker in wiring.items():
            self.assertIn(marker, Path(path).read_text(encoding="utf-8"), path)
        self.assertIn("不鋪陳", OPENING_NO_PREAMBLE_RULE)


if __name__ == "__main__":
    unittest.main()
