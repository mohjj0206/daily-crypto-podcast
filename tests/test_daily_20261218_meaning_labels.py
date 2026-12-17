"""Mo 2026-12-18：圖卡每行意義＋數字、素材跨集去重/即時優先。"""
import unittest

from media.scene_engine.fresh_materials import queries_for_topics
from media.scene_engine.numbers import extract_numbers
from media.scene_engine.planner import plan_episode
from media.scene_engine.library import Library, LibraryItem
from media.scene_engine.verify import presentation_gate_reasons


def meanings(text):
    return {n.label_zh: n.context_zh for n in extract_numbers(text)}


class MeaningLabels(unittest.TestCase):
    def test_etf_flows_carry_who_and_span(self):
        m = meanings(
            "最新公布的12月16日，美國現貨比特幣ETF單日淨流出2.816億美元，"
            "連續第五天流出，五天合計10.59億美元。")
        self.assertIn("單日淨流出", m["2.816 億美元"])
        self.assertIn("五天合計", m["10.59 億美元"])

    def test_each_fund_named(self):
        m = meanings("富達那檔流出1.379億美元，貝萊德流出1.208億美元，"
                     "灰度流出2,290萬美元。")
        self.assertEqual(m["1.379 億美元"], "富達ETF流出")
        self.assertEqual(m["1.208 億美元"], "貝萊德ETF流出")
        self.assertEqual(m["2,290 萬美元"], "灰度ETF流出")

    def test_market_cap_gap_and_counts(self):
        m = meanings("現在市值1,827億美元，泰達幣1,716億美元，差距拉開到111億美元。")
        self.assertEqual(m["1,716 億美元"], "泰達幣市值")
        self.assertEqual(m["111 億美元"], "市值差距")
        m = meanings("大戶五天加了約45,931顆。交易所一週搬走46,601顆比特幣。")
        self.assertEqual(m["約 45,931 顆"], "大戶五天增持")
        self.assertEqual(m["46,601 顆"], "交易所一週淨流出")

    def test_meaningless_number_has_no_label(self):
        self.assertEqual(meanings("流出1.5億美元。")["1.5 億美元"], "")

    def test_gate_blocks_bare_number_lines(self):
        scenes = [{"scene_type": "video", "duration_sec": 10,
                   "text_spec": {"lines": ["BTC 2.816 億美元"]},
                   "presentation": {"combo": "x/y"}}]
        self.assertTrue(any("meaningless" in r
                            for r in presentation_gate_reasons(scenes)))

    def test_recent_assets_avoided_and_fresh_preferred(self):
        def item(aid, cats=()):
            return LibraryItem(id=aid, type="video", file=f"{aid}.mp4",
                               keywords=["華爾街", "交易所", "盤面"],
                               categories=list(cats), path=f"{aid}.mp4")
        lib = Library(items=[item("old_wall"), item("fresh_one",
                                                   ["fresh_daily"])])
        segs = [{"text": "華爾街交易所盤面今天很熱鬧。", "duration_sec": 8,
                 "slide": 1, "slide_title": "盤面"}]
        plan = plan_episode(segs, lib, asset_history=[
            {"date": "2026-12-17", "asset_ids": ["old_wall"]}])
        self.assertEqual(plan["scenes"][0]["asset_id"], "fresh_one")
        self.assertEqual(plan["stats"]["recent_reused_count"], 0)
        self.assertEqual(plan["stats"]["fresh_asset_count"], 1)

    def test_fresh_queries_follow_topics(self):
        qs = queries_for_topics(["ETF連五天流出", "日本央行決策"])
        self.assertTrue(any("wall street" in q for q in qs))
        self.assertTrue(any("tokyo" in q for q in qs))


if __name__ == "__main__":
    unittest.main()
