"""2026-12-19 日報 run 50448129178 publish gate 第二次擋下修復。

唯一理由 asset_overlap_too_high:0.37>0.25。根因：
1. history 在 gate 裁決前寫入並經 cache 跨 run 保存，同日被擋
   未公開的嘗試成為「近 3 集」，重跑跟自己比 overlap。
2. overlap 超標不觸發 fresh 補缺，planner 放行 recent 累積超標，
   整集渲完才被擋，無自癒。

修復原則：門檻不放寬——同日 history 不計入 overlap（比已公開
前集）；planner 預算自癒（換非 recent 素材、換不到降級文字卡）；
renderer overlap 超標觸發 fresh 補缺重規劃。
"""
import unittest

from media.material_system import (
    exclude_same_day, overlap_gate_reasons, overlap_rate)
from media.scene_engine.library import Library, LibraryItem
from media.scene_engine.planner import plan_episode

TODAY = "2026-12-19"


def _item(aid):
    return LibraryItem(
        id=aid, type="video", file=f"{aid}.mp4", title_zh="比特幣盤面",
        keywords=["比特幣盤面", "交易螢幕", "盯盤"],
        categories=["market_price"], path=f"{aid}.mp4")


def _segments(n=8):
    return [{"text": "比特幣盤面反彈，交易螢幕盯盤中，賣壓還沒結束。",
             "duration_sec": 20.0, "slide": i + 1,
             "slide_title": "盤面觀察", "speaker": "女"}
            for i in range(n)]


class SameDayHistoryExcluded(unittest.TestCase):
    def test_overlap_rate_excludes_same_day(self):
        history = [{"date": "2026-12-18", "asset_ids": ["old1"]},
                   {"date": TODAY, "asset_ids": ["a", "b", "c", "d"]}]
        self.assertEqual(
            overlap_rate(["a", "b", "c", "d"], history, "asset_ids"), 1.0)
        self.assertEqual(
            overlap_rate(["a", "b", "c", "d"], history, "asset_ids",
                         exclude_date=TODAY), 0.0)

    def test_gate_excludes_same_day_asset_and_presentation(self):
        asset_history = [{"date": TODAY,
                          "asset_ids": ["a", "b", "c", "d"]}]
        pres_history = [{"date": TODAY, "combos": ["x/full"] * 4}]
        reasons = overlap_gate_reasons(
            ["a", "b", "c", "d"], ["x/full"] * 4,
            asset_history, pres_history, today_str=TODAY)
        self.assertEqual(reasons, [])
        # 不帶 today_str 時舊行為不變，閘門照擋（門檻未放寬）
        reasons = overlap_gate_reasons(
            ["a", "b", "c", "d"], ["x/full"] * 4,
            asset_history, pres_history)
        self.assertTrue(any(r.startswith("asset_overlap_too_high")
                            for r in reasons))

    def test_exclude_same_day_noop_without_today(self):
        history = [{"date": TODAY, "asset_ids": ["a"]}]
        self.assertEqual(exclude_same_day(history, None), history)
        self.assertEqual(exclude_same_day(history, TODAY), [])

    def test_planner_ignores_same_day_attempt(self):
        library = Library(items=[_item(f"f{i}") for i in range(8)])
        history = [{"date": TODAY,
                    "asset_ids": [f"f{i}" for i in range(8)]}]
        plan = plan_episode(_segments(), library,
                            asset_history=history, today_str=TODAY)
        self.assertEqual(plan["stats"]["asset_overlap_before_budget"], 0.0)
        self.assertEqual(plan["stats"]["asset_overlap_rate"], 0.0)
        self.assertEqual(plan["stats"]["recent_reused_count"], 0)


class OverlapBudgetSelfHeal(unittest.TestCase):
    def test_budget_downgrades_until_within_limit(self):
        # 非 recent 只夠 5 幕、recent 6 項：初版 overlap 3/8=0.375
        # 超標，預算自癒後必須 <=0.25 且真實占比維持 >=0.6。
        fresh = [_item(f"f{i}") for i in range(5)]
        recent = [_item(f"r{i}") for i in range(6)]
        library = Library(items=fresh + recent)
        history = [{"date": "2026-12-18",
                    "asset_ids": [f"r{i}" for i in range(6)]}]
        plan = plan_episode(_segments(), library,
                            asset_history=history, today_str=TODAY)
        stats = plan["stats"]
        self.assertGreater(stats["asset_overlap_before_budget"], 0.25)
        self.assertLessEqual(stats["asset_overlap_rate"], 0.25)
        self.assertTrue(stats["overlap_budget_actions"])
        self.assertGreaterEqual(stats["real_ratio"], 0.6)
        self.assertFalse(any("asset_overlap" in v
                             for v in plan["violations"]))

    def test_budget_replaces_with_non_recent_when_available(self):
        # recent 素材關鍵字較強先被選中，但庫裡有非 recent 替代：
        # 自癒應換材而非降級，真實占比不掉。
        strong_recent = [LibraryItem(
            id=f"r{i}", type="video", file=f"r{i}.mp4",
            title_zh="比特幣盤面", keywords=["比特幣盤面", "交易螢幕", "盯盤"],
            categories=["market_price"], path=f"r{i}.mp4")
            for i in range(6)]
        weak_fresh = [LibraryItem(
            id=f"f{i}", type="video", file=f"f{i}.mp4",
            title_zh="盤面", keywords=["盤面"],
            categories=["market_price"], path=f"f{i}.mp4")
            for i in range(8)]
        library = Library(items=strong_recent + weak_fresh)
        history = [{"date": "2026-12-18",
                    "asset_ids": [f"r{i}" for i in range(6)]}]
        plan = plan_episode(_segments(), library,
                            asset_history=history, today_str=TODAY)
        self.assertLessEqual(plan["stats"]["asset_overlap_rate"], 0.25)
        self.assertGreaterEqual(plan["stats"]["real_ratio"], 0.6)


if __name__ == "__main__":
    unittest.main()
