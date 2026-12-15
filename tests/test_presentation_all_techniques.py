"""簡報技巧全保留＋擴充回歸（Mo 2026-12-15 13:33）。

24 種技巧一個都留下來、適合情境拿出來用，再擴充新技巧：
- ALL_TECHNIQUES 登錄表與 KIND_PRESENTATIONS 情境對照一致，
  每種技巧至少一個情境選得到（不留死技巧）。
- 每種技巧都能繪製（emphasis 弱/中/滿），不炸、不空白。
- 情境守門：圓餅/雷達/漏斗等需要足夠數據點，不硬套。
- 情境提示：開場數字衝擊、結尾清單卡優先。
"""
import unittest

from media.scene_engine import presentation as pres

SPEC = {
    "title_zh": "比特幣失守四萬五", "source_note": "幣圈報報整理",
    "series": [
        {"label": "比特幣", "value": 45721, "display": "45,721美元",
         "highlight": True, "time_label": "週一", "pct": -4.2,
         "pct_display": "-4.2%"},
        {"label": "以太坊", "value": 3200, "display": "3,200美元",
         "time_label": "週二"},
        {"label": "索拉納", "value": 180, "display": "180美元",
         "time_label": "週三"},
        {"label": "狗狗幣", "value": 42, "display": "42",
         "time_label": "週四"},
    ],
    "events": [
        {"label": "今晚", "display": "PPI公布", "text": "利率週第一擊",
         "highlight": True},
        {"label": "週四", "display": "歐英央行", "text": "利率決議"},
    ],
}


class AllTechniquesTests(unittest.TestCase):
    def test_registry_matches_rotation(self):
        in_rotation = set()
        for options in pres.KIND_PRESENTATIONS.values():
            in_rotation.update(options)
        assert in_rotation == set(pres.ALL_TECHNIQUES), (
            in_rotation ^ set(pres.ALL_TECHNIQUES))
        assert len(pres.ALL_TECHNIQUES) >= 34

    def test_every_technique_renders(self):
        for ct in pres.ALL_TECHNIQUES:
            for emphasis in (0.3, 0.85, 1.0):
                img = pres.render_presentation(
                    SPEC, {"chart_type": ct, "layout": "full"}, emphasis)
                assert img.size == (1920, 1080), ct

    def test_data_guards_not_forced(self):
        single = {"series": [{"label": "恐懼指數", "value": 5,
                              "display": "5分"}]}
        chosen = pres.choose_presentation(single, [], [])
        assert chosen["chart_type"] not in (
            "pie_chart", "radar", "funnel", "candlestick", "scatter")

    def test_hint_prefers_wow(self):
        spec = {"_hint": "opening", "series": [
            {"label": "比特幣", "value": 45721,
             "display": "45,721美元"}]}
        assert pres.choose_presentation(spec, [], [])["chart_type"] in (
            "number_impact", "full_bigtext")
        spec = {"_hint": "closing", "kind_hint": "text", "series": [
            {"label": "重點", "value": None, "display": "看PPI"}]}
        assert pres.choose_presentation(spec, [], [])[
            "chart_type"] == "checklist_card"

    def test_share_picks_pie_or_donut_in_rotation(self):
        spec = {"is_share": True, "series": [
            {"label": "比特幣", "value": 55, "display": "55%"},
            {"label": "以太坊", "value": 30, "display": "30%"},
            {"label": "其他", "value": 15, "display": "15%"}]}
        seen = set()
        used = []
        for _ in range(6):
            chosen = pres.choose_presentation(spec, [], used)
            seen.add(chosen["chart_type"])
            used.append(chosen["combo"])
        assert seen & {"pie_chart", "donut_share"}, seen


if __name__ == "__main__":
    unittest.main()
