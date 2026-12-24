"""簡報技巧併入收尾（Mo 2026-12-19 同意繼續處理 repo 做完）。

四函式併入、疊加技巧接正式產線（choose_for_line 每幕選並記入
歷史）、beginner/miaodong 歷史持久化、inventory 計數器 bug。
"""
import pathlib
import unittest
from collections import Counter

from media.presentation_capability import (
    LEARNED_TECHNIQUES, choose_for_line, reset_line_episode)
from presentation_techniques import (
    draw_emphasis, drawable_overlay_techniques, keyword_sync_reveal,
    simplified_redraw_plan, storyboard_alignment_check)

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPEC = {"series": [{"value": v} for v in [44, 45, 43, 46, 47]]}


class TestLearnedFunctionsMerged(unittest.TestCase):
    def test_storyboard_alignment(self):
        ok = [{"narration": "比特幣漲了。", "visual": "k線",
               "duration": 4, "layout": "a"},
              {"narration": "ETF 卻撤出。", "visual": "流向圖",
               "duration": 5, "layout": "b"}]
        self.assertEqual(storyboard_alignment_check(ok), [])
        bad = [{"narration": "一句。又一句。", "visual": "",
                "duration": 9, "layout": "a"}]
        self.assertGreaterEqual(len(storyboard_alignment_check(bad)), 3)

    def test_keyword_sync_and_redraw(self):
        out = keyword_sync_reveal("比特幣漲了，ETF 撤出",
                                  ["ETF", "比特幣"], 10)
        self.assertEqual([o["keyword"] for o in out],
                         ["比特幣", "ETF"])
        plan = simplified_redraw_plan(
            [("a", 1), ("b", 9), ("c", 2), ("d", 3), ("e", 4)])
        self.assertLessEqual(len(plan), 4)
        self.assertIn(9, [p["value"] for p in plan])

    def test_draw_emphasis(self):
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (200, 200), "white")
        d = ImageDraw.Draw(img)
        draw_emphasis(d, "range_box", (10, 10, 100, 100))
        draw_emphasis(d, "arrow", (10, 100, 100, 10))
        draw_emphasis(d, "conclusion", (10, 120, 190, 180))
        with self.assertRaises(ValueError):
            draw_emphasis(d, "nope", (0, 0, 1, 1))


class TestOverlayWiredIntoProduction(unittest.TestCase):
    def test_choose_for_line_picks_and_rotates_overlay(self):
        reset_line_episode("daily")
        hist, seen = [], Counter()
        import math
        for ep in range(math.ceil(
                len(drawable_overlay_techniques()) / 3) + 2):
            combos = []
            for _ in range(3):
                pick = choose_for_line("daily", SPEC, history=hist)
                self.assertEqual(len(pick["overlay_techniques"]), 1)
                t = pick["overlay_techniques"][0]
                self.assertIn(t, LEARNED_TECHNIQUES)
                seen[t] += 1
                combos += [pick["combo"], f"{t}/overlay"]
            hist.append({"date": f"sim-{ep}", "combos": combos})
            reset_line_episode("daily")
        # 合理性匹配（Mo 2026-12-24）：同一幕只輪替適配技巧，
        # 主題限定/聲音/空名牌技巧不得為了全覆蓋亂入此幕；
        # 全池覆蓋由模擬富情境幕驗證（test_daily_20261222）。
        self.assertTrue(set(seen) <= set(drawable_overlay_techniques()))
        self.assertGreaterEqual(len(seen), 5)
        for irrational in ("sound_design_hits", "v2_procedural_sfx_wave",
                           "v2_crosstalk_rhythm", "camera_push_grade",
                           "v2_laomo_desk", "v2_sol_etf_flows"):
            self.assertNotIn(irrational, seen)
        self.assertLessEqual(max(seen.values()), 6)


class TestHistoryPersistence(unittest.TestCase):
    def test_beginner_miaodong_in_cache_and_writeback(self):
        for rel in (".github/actions/prepare-production-environment"
                    "/action.yml",
                    ".github/actions/persist-production-media"
                    "/action.yml",
                    ".github/workflows/render.yml"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("presentation_history_beginner.json", text,
                          rel)
            self.assertIn("presentation_history_miaodong.json", text,
                          rel)
        persist = (ROOT / ".github/actions/persist-production-media"
                   "/action.yml").read_text(encoding="utf-8")
        self.assertIn("Commit presentation history back", persist)

    def test_inventory_counters_defined(self):
        text = (ROOT / ".github/workflows"
                "/media_library_inventory.yml").read_text(
                    encoding="utf-8")
        self.assertIn("prov=collections.Counter()", text)
        self.assertIn("mtype=collections.Counter()", text)


if __name__ == "__main__":
    unittest.main()
