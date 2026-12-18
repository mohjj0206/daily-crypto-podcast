"""輪替真的輪（Mo 2026-12-19）：同樣數據連跑多集，組合必須真的換，
不是只換版面、圖表類型寫死。"""
import unittest

from media.scene_engine.presentation import choose_presentation

SPECS = [
    {"series": [{"value": v, "time_label": f"d{i}"}
                for i, v in enumerate([44, 45, 43, 46, 47])]},
    {"series": [{"value": 3}, {"value": -2}, {"value": 5}]},
    {"series": [{"value": 60}, {"value": 40}], "is_share": True},
    {"series": [{"value": v} for v in [9, 7, 5, 3, 1]]},
    {"chart_type": "index_gauge", "series": [{"value": 5}]},
    {"chart_type": "price_change", "series": [{"value": 43800}]},
    {"series": [{"value": 27.5}]},
    {"events": [{"label": "x"}],
     "series": [{"value": 1}, {"value": 2}]},
]


def run_episodes(n=6):
    hist, episodes = [], []
    for ep in range(n):
        used = []
        for spec in SPECS:
            used.append(choose_presentation(spec, hist, used)["combo"])
        episodes.append(used)
        hist.append({"date": f"2026-12-{19 + ep}", "combos": used})
    return episodes


class TestRotationReal(unittest.TestCase):
    def test_same_episode_no_duplicate_combo(self):
        for used in run_episodes():
            self.assertEqual(len(set(used)), len(used))

    def test_adjacent_episodes_mostly_different(self):
        eps = run_episodes()
        for a, b in zip(eps, eps[1:]):
            same = sum(1 for x, y in zip(a, b) if x == y)
            self.assertLessEqual(same, 1, f"相鄰集幾乎沒換: {a} vs {b}")

    def test_chart_type_itself_rotates_not_only_layout(self):
        eps = run_episodes()
        for a, b in zip(eps, eps[1:]):
            same_type = sum(1 for x, y in zip(a, b)
                            if x.split("/")[0] == y.split("/")[0])
            self.assertLessEqual(
                same_type, 2, f"只換版面不換類型: {a} vs {b}")

    def test_six_episodes_wide_technique_coverage(self):
        types = {c.split("/")[0] for used in run_episodes() for c in used}
        self.assertGreaterEqual(len(types), 24)


if __name__ == "__main__":
    unittest.main()
