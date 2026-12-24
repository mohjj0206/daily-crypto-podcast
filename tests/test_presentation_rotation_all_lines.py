"""全部技巧輪流用（Mo 2026-12-19）：學新忘舊、固定那幾項禁止。

每版型連跑 6 集模擬：技巧分布、相鄰重複率、未用項隨集數
歸零或被排到；疊加技巧（2026-12-19 新增 10 項）同樣輪替。
"""
import unittest
from collections import Counter

from media.presentation_capability import (
    LINE_TECHNIQUES, choose_for_line, line_techniques,
    reset_line_episode)
from media.scene_engine.presentation import ALL_TECHNIQUES
from presentation_techniques import (
    LEARNED_TECHNIQUES, choose_overlay_techniques,
    drawable_overlay_techniques)

SPECS = [
    {"series": [{"value": v, "time_label": f"d{i}"}
                for i, v in enumerate([44, 45, 43, 46, 47])]},
    {"series": [{"label": "多方", "value": 3, "display": "+3%"},
                {"label": "空方", "value": -2, "display": "-2%"}]},
    # vs_cards 須實質內容（Mo 2026-12-24 合理性第二批）
    {"series": [{"label": f"維度{i}年增", "value": v}
                for i, v in enumerate([9, 7, 5, 3, 1])]},
    # radar 須>=5同口徑維度（同批）
    {"series": [{"value": 60}, {"value": 40}], "is_share": True},
    {"series": [{"value": v} for v in [9, 7, 5, 3, 1]]},
    {"chart_type": "index_gauge", "series": [{"value": 5}]},
    {"chart_type": "price_change", "series": [{"value": 43800}]},
    {"series": [{"value": 27.5}]},
    {"events": [{"label": "x"}],
     "series": [{"value": 1}, {"value": 2}]},
    {"series": [{"value": 3}, {"value": -2}, {"value": 5}]},  # compare>=3
]
LINES = ["daily", "book", "shorts", "tutorial", "laomo",
         "story", "beginner", "miaodong"]


def run_line(line, episodes=6):
    reset_line_episode(line)
    hist, eps = [], []
    for ep in range(episodes):
        used = []
        for spec in SPECS:
            pick = choose_for_line(line, spec, history=hist,
                                   used_this_episode=used)
            used.append(pick["combo"])
        eps.append(used)
        hist.append({"date": f"sim-{ep}", "combos": used})
        reset_line_episode(line)
    return eps


class TestAllLinesRotate(unittest.TestCase):
    def test_every_line_covers_most_of_its_subset_in_6_episodes(self):
        for line in LINES:
            eps = run_line(line)
            used_types = {c.split("/")[0] for e in eps for c in e}
            subset = set(line_techniques(line))
            # 6 集 x 9 幕 = 54 格，子集技巧應覆蓋八成以上；
            # 未覆蓋者須是該線子集內但數據性質未觸發者，
            # 長期未用加權保證後續集數排到（見 10 集測試）。
            self.assertGreaterEqual(
                len(used_types & subset), len(subset) * 0.8,
                f"{line} 覆蓋不足: {sorted(subset - used_types)}")

    def test_adjacent_episodes_not_fixed(self):
        for line in LINES:
            eps = run_line(line)
            for a, b in zip(eps, eps[1:]):
                same = sum(1 for x, y in zip(a, b) if x == y)
                self.assertLessEqual(same, 1, f"{line} 相鄰集固定")

    def test_distribution_not_dominated(self):
        for line in LINES:
            eps = run_line(line)
            counts = Counter(c.split("/")[0] for e in eps for c in e)
            # 10 幕/集（2026-12-24 加 radar 合格形狀幕）上限 5
            self.assertLessEqual(max(counts.values()), 5,
                                 f"{line} 單一技巧霸榜 {counts}")

    def test_daily_10_episodes_covers_all_34(self):
        eps = run_line("daily", episodes=10)
        used_types = {c.split("/")[0] for e in eps for c in e}
        self.assertEqual(used_types, set(ALL_TECHNIQUES),
                         f"未用: {sorted(set(ALL_TECHNIQUES)-used_types)}")

    def test_overlay_learned_techniques_all_rotate(self):
        # overlay 只選可繪 v2 技巧並全部輪替（2026-12-22：非 v2
        # 技巧畫不出卻記 applied）；其餘技巧仍在盤點、不刪除。
        import math
        drawable = drawable_overlay_techniques()
        episodes = math.ceil(len(drawable) / 3)
        hist, seen = [], set()
        for ep in range(episodes):
            picks = choose_overlay_techniques(hist, count=3)
            self.assertEqual(len(set(picks)), 3)
            seen.update(picks)
            hist.append({"date": str(ep), "combos": picks})
        self.assertEqual(seen, set(drawable))
        self.assertEqual(len(drawable), len(LEARNED_TECHNIQUES))

    def test_beginner_miaodong_have_own_subsets(self):
        self.assertEqual(set(line_techniques("beginner")),
                         set(LINE_TECHNIQUES["book"]))
        self.assertEqual(set(line_techniques("miaodong")),
                         set(LINE_TECHNIQUES["tutorial"]))


if __name__ == "__main__":
    unittest.main()
