"""2026-12-22 下午寫死審計迴歸：hint 跨 kind 驚艷池、訂閱 CTA
生產接線、老莫 publish workflow 逐集寫死標題/說明/縮圖。"""
import pathlib
import unittest

from media.scene_engine import presentation as pres

ROOT = pathlib.Path(__file__).resolve().parents[1]

TREND = {"title_zh": "比特幣一週走勢", "series": [
    {"label": "比特幣", "value": 47000, "display": "47,000美元",
     "time_label": "週一"},
    {"label": "比特幣", "value": 46000, "display": "46,000美元",
     "time_label": "週二"},
    {"label": "比特幣", "value": 45721, "display": "45,721美元",
     "time_label": "週三"},
]}


class TestHintCrossKindPool(unittest.TestCase):
    def test_opening_hint_reaches_wow_on_trend(self):
        # trend 池原本沒有 number_impact/full_bigtext，hint 加分落空
        spec = dict(TREND, _hint="opening")
        self.assertEqual(pres.classify_data(spec), "trend")
        chosen = pres.choose_presentation(spec, [], [])
        self.assertIn(chosen["chart_type"],
                      ("number_impact", "full_bigtext"))

    def test_section_and_closing_hint_reach_wow_on_trend(self):
        chosen = pres.choose_presentation(
            dict(TREND, _hint="section"), [], [])
        self.assertEqual(chosen["chart_type"], "section_title")
        chosen = pres.choose_presentation(
            dict(TREND, _hint="closing"), [], [])
        self.assertEqual(chosen["chart_type"], "checklist_card")

    def test_hint_still_rotates_with_history(self):
        # 近期集集用 number_impact 時，開場不寫死同一種：歷史罰分
        # 蓋過 hint 加分，換 full_bigtext 或回到 trend 池輪替
        hist = [{"date": f"d{i}",
                 "combos": ["number_impact/full",
                            "full_bigtext/full"]}
                for i in range(6)]
        chosen = pres.choose_presentation(
            dict(TREND, _hint="opening"), hist, [])
        self.assertNotIn(chosen["chart_type"],
                         ("number_impact", "full_bigtext"))

    def test_no_hint_unchanged_pool(self):
        chosen = pres.choose_presentation(dict(TREND), [], [])
        self.assertIn(chosen["chart_type"],
                      pres.KIND_PRESENTATIONS["trend"])


class TestSubscribeCtaWiring(unittest.TestCase):
    def test_packaging_check_calls_subscribe_cta(self):
        src = (ROOT / "script_writer.py").read_text(encoding="utf-8")
        self.assertIn("check_subscribe_cta(full_script)", src)
        self.assertIn('"subscribe_cta": subscribe_cta', src)


class TestLaomoPublishWorkflowInputs(unittest.TestCase):
    def test_no_hardcoded_episode_copy(self):
        src = (ROOT / ".github/workflows/publish_daily_laomo.yml"
               ).read_text(encoding="utf-8")
        self.assertNotIn("2026年12月16日", src)
        self.assertNotIn("六成比特幣在虧損", src)
        for key in ("main_title", "shorts_title", "main_description",
                    "thumb_path"):
            self.assertIn(f"inputs.{key}", src)


if __name__ == "__main__":
    unittest.main()
