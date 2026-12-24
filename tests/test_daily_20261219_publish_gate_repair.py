"""2026-12-19 日報 run 50439615566 publish gate 擋公開修復。

兩道閘門擋下整集未公開：
1. 包裝標題關鍵詞未出現在開頭 30 秒口播（標題寫稿前選定，
   步驟 B prompt 沒拿到包裝鉤子）。
2. scene 61 meaningless_number_lines（泛用意義標籤仍上卡）。

修復原則：不放寬閘門，在來源自癒——鉤子進寫稿 prompt、標題
改用通過一致性檢查的候選、泛用標籤數字不上卡。
"""
import unittest

from media.scene_engine.numbers import extract_numbers
from media.scene_engine.planner import _chart_spec, presentation_spec_for_scene
from media.scene_engine.renderer import _text_spec
from media.meaning_gate import card_reasons
from script_writer import (align_packaging_market_data,
                           check_title_content_consistency,
                           repair_title_for_opening)


class TitleRepair(unittest.TestCase):
    SCRIPT = (
        "女：[SLIDE_1]比特幣現貨價46,864美元，MVRV Z-Score負0.13，"
        "情緒極度恐慌，籌碼正在換手。男：汪，這是底部還是還沒跌完？"
    )

    def test_missing_keywords_fall_back_to_passing_candidate(self):
        title, repaired_from = repair_title_for_opening(
            "恐慌指數摜破12！空頭真的勝券在握了嗎？從MVRV綠色區看量子威脅",
            [{"title": "比特幣46,864美元與MVRV負0.13：籌碼換手戰開打"}],
            "MVRV負0.13與量子威脅交鋒",
            self.SCRIPT,
        )
        self.assertEqual(title, "比特幣46,864美元與MVRV負0.13：籌碼換手戰開打")
        self.assertIn("恐慌指數摜破", repaired_from)

    def test_passing_title_kept(self):
        title, repaired_from = repair_title_for_opening(
            "比特幣46,864美元與MVRV負0.13：籌碼換手戰開打",
            [], "", self.SCRIPT)
        self.assertEqual(title, "比特幣46,864美元與MVRV負0.13：籌碼換手戰開打")
        self.assertIsNone(repaired_from)

    def test_no_passing_candidate_keeps_original_for_gate(self):
        # 全不通過就保留原標題，讓 publish gate 照常擋下，
        # 文不對題不得靠修復放行。
        title, repaired_from = repair_title_for_opening(
            "恐慌指數摜破12！空頭真的勝券在握了嗎？",
            [{"title": "以太幣暴漲創新高！多頭全面進攻"}],
            "", self.SCRIPT)
        self.assertEqual(title, "恐慌指數摜破12！空頭真的勝券在握了嗎？")
        self.assertIsNone(repaired_from)



class TitleKeywordTrailingVerb(unittest.TestCase):
    def test_usd_touch_keyword_matches_opening(self):
        # 2026-12-25 日報 run 51678668542：標題「差25美元碰5萬」
        # 抽出關鍵詞「美元碰」，開頭口播沒有「碰」字被誤擋上傳。
        result = check_title_content_consistency(
            "差25美元碰5萬！BTC退回48,346、恐懼指數13，誰在買？",
            "女：[SLIDE_1]比特幣昨天衝到49,975美元，距離50,000美元"
            "只差25美元，結果還是退回來，現在48,346美元；"
            "恐懼與貪婪指數只有13。男：汪，25美元連聖誕大餐都買不起。")
        self.assertNotIn("美元碰", result["missing_keywords"])

    def test_direction_keyword_still_blocked(self):
        # 尾字是方向詞不適用容忍：標題說漲、口播說跌照擋。
        result = check_title_content_consistency(
            "比特幣漲翻天！多頭全面進攻",
            "女：[SLIDE_1]比特幣今天下跌，價格一路往下，"
            "恐懼指數只有13。男：汪，先別急著接刀。")
        self.assertTrue(result["publish_blocked"])


class PackagingDataAlignment(unittest.TestCase):
    def test_reuse_script_packaging_matches_narration_facts(self):
        # 2026-12-25：縮圖/說明欄 BTC $49,975 +0.00% vs 口播
        # 48,346 +2.6%。包裝數據以劇本 facts 為準。
        mdata = {"cur_p": "49975", "btc_pct": 0.0, "fng_num": 13}
        sdata = {"facts": [
            {"entity": "BTC盤中最高價（OKX）", "value": 49975},
            {"entity": "BTC現價", "value": 48346},
            {"entity": "BTC 24小時漲幅", "value": 2.6},
        ]}
        aligned, ok = align_packaging_market_data(mdata, sdata)
        self.assertTrue(ok)
        self.assertEqual(aligned["cur_p"], "48346")
        self.assertEqual(aligned["btc_pct"], 2.6)
        self.assertEqual(mdata["cur_p"], "49975")  # 不改原 dict

    def test_no_fact_keeps_market_data(self):
        mdata = {"cur_p": "49975", "btc_pct": 0.0}
        aligned, ok = align_packaging_market_data(mdata, {"facts": []})
        self.assertFalse(ok)
        self.assertEqual(aligned, mdata)

class MeaninglessSourceFilter(unittest.TestCase):
    def test_text_spec_drops_generic_meaning_lines(self):
        scene = {"numbers": [
            {"label_zh": "1,827億美元", "context_zh": "市值"},
            {"label_zh": "2.816億美元", "context_zh": "美國現貨比特幣ETF單日淨流出"},
        ]}
        spec = _text_spec(scene, "以太幣奪回第二")
        self.assertEqual(
            spec["lines"], ["美國現貨比特幣ETF單日淨流出 2.816億美元"])
        self.assertEqual(card_reasons({"text_spec": spec}), [])

    def test_text_spec_meaningless_title_falls_back(self):
        scene = {"numbers": [], "chart_spec": {"title_zh": "1,827億"}}
        spec = _text_spec(scene, "以太幣奪回第二，ETF卻在撤")
        self.assertEqual(spec["title"], "以太幣奪回第二，ETF卻在撤")

    def test_presentation_spec_drops_generic_meaning(self):
        scene = {
            "scene_type": "bignum",
            "slide_title": "資金流向",
            "numbers": [
                {"label_zh": "1,827億美元", "context_zh": "市值", "value": 1},
                {"label_zh": "2.816億美元",
                 "context_zh": "美國現貨比特幣ETF單日淨流出", "value": 2},
            ],
            "bignum_spec": {"title_zh": "資金流向", "value": 2,
                            "display": "2.816億美元"},
            "text": "資金流向出現變化。",
        }
        spec = presentation_spec_for_scene(scene)
        labels = [row["label"] for row in spec["series"]]
        self.assertNotIn("市值", labels)
        self.assertEqual(card_reasons({"presentation_spec": spec}), [])

    def test_bignum_generic_title_falls_to_text_card(self):
        scene = {
            "scene_type": "bignum",
            "slide_title": "",
            "numbers": [],
            "bignum_spec": {"title_zh": "關鍵數字", "value": 12,
                            "display": "12"},
            "text": "市場情緒降到極度恐慌，投資人先看籌碼有沒有換手。",
        }
        spec = presentation_spec_for_scene(scene)
        self.assertEqual(card_reasons({"presentation_spec": spec}), [])
        for row in spec["series"]:
            self.assertNotEqual(row["label"], "關鍵數字")

    def test_chart_spec_series_labels_meaningful(self):
        text = ("比特幣價格46,864美元，以太幣價格1,493美元，"
                "兩者24小時都出現明顯波動。")
        spec = _chart_spec(extract_numbers(text), {"text": text})
        if spec is not None:
            self.assertEqual(card_reasons({"chart_spec": spec}), [])


if __name__ == "__main__":
    unittest.main()
