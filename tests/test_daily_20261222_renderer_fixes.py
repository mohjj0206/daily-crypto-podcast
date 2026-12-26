"""2026-12-22 日報 renderer 根因回歸測試。

根因清單：thermometer bulb 210px 溢出＋abs 負值、標題 fallback
內圖重複、renderer 分組跨主題、planner 優先 index_gauge 致字幕
資金費率畫面恐懼、choose_overlay 選非 v2 技巧畫不出卻記
applied、主持 214px 太小、無數值空白幕。
"""
import unittest

from PIL import Image

from media.avatar_compositor import host_layout
from media.scene_engine import charts as chart_mod
from media.scene_engine import presentation as pres
from media.scene_engine.numbers import extract_numbers
from media.scene_engine.planner import _chart_spec, plan_scenes
from media.scene_engine.renderer import _group_segments
from media.v2_overlay import V2_TECHNIQUES, apply_v2_overlay_png
from presentation_techniques import (
    choose_overlay_techniques, drawable_overlay_techniques)


class TestThermometer(unittest.TestCase):
    def test_bulb_inside_safe_rect_with_margin(self):
        spec = {"chart_type": "index_gauge", "title_zh": "恐懼貪婪指數",
                "series": [{"label": "恐懼貪婪指數", "value": 12,
                            "display": "12", "highlight": True}]}
        img = pres.render_presentation(
            spec, {"chart_type": "thermometer", "layout": "full"})
        # bulb 區（x 約 498..642）不得有像素溢出 SAFE_RECT 下緣
        y1 = pres.SAFE_RECT[3]
        overflow = sum(
            1 for y in range(y1 + 1, pres.SUBTITLE_TOP - 10)
            for x in range(450, 720)
            if img.getpixel((x, y)) != chart_mod.BG)
        self.assertEqual(overflow, 0)

    def test_negative_funding_never_thermometer_or_gauge(self):
        spec = {"title_zh": "資金費率",
                "series": [{"label": "資金費率", "value": -0.01,
                            "display": "-0.01%", "highlight": True}]}
        self.assertNotIn("thermometer", pres.KIND_PRESENTATIONS["single"])
        for hist in ([], [{"combos": ["number_impact/full",
                                      "full_bigtext/full",
                                      "bignum_cards/full"]}]):
            pick = pres.choose_presentation(spec, hist, [])
            self.assertNotIn(pick["chart_type"],
                             ("thermometer", "gauge_arc", "index_gauge",
                              "progress_ring"))

    def test_out_of_range_index_not_gauge(self):
        spec = {"chart_type": "index_gauge", "title_zh": "指數",
                "series": [{"label": "指數", "value": 18000,
                            "display": "18000", "highlight": True}]}
        pick = pres.choose_presentation(spec, [], [])
        self.assertNotIn(pick["chart_type"],
                         ("thermometer", "gauge_arc", "index_gauge",
                          "progress_ring"))


class TestTitleDedupAndNoValue(unittest.TestCase):
    def test_inner_chart_without_header(self):
        spec = {"chart_type": "bar_compare", "title_zh": "漲跌幅比較",
                "series": [{"label": "比特幣漲幅", "value": 1.0,
                            "display": "+1%"},
                           {"label": "以太幣漲幅", "value": 2.0,
                            "display": "+2%"}],
                "source_note": "幣圈報報整理"}
        inner = chart_mod._render_chart_image(spec, include_header=False)
        # header 區（標題列）全為底色：標題只由外層 canvas 畫一次
        header_pixels = sum(
            1 for y in range(50, 170) for x in range(60, 1200)
            if inner.getpixel((x, y)) != chart_mod.BG)
        self.assertEqual(header_pixels, 0)

    def test_no_value_not_blank(self):
        for series in ([], [{"label": "資金費率", "value": None,
                             "display": "費率貼地"}]):
            spec = {"title_zh": "資金費率", "series": series}
            img = pres.render_presentation(
                spec, {"chart_type": "bar_compare", "layout": "full"})
            non_bg = sum(1 for px in img.getdata()
                         if px != chart_mod.BG)
            self.assertGreater(non_bg, 5000)


class TestBeatSelection(unittest.TestCase):
    def test_funding_beat_not_fear_gauge(self):
        text = "比特幣資金費率-0.01%，恐懼貪婪指數只有12"
        numbers = extract_numbers(text)
        spec = _chart_spec(numbers, {"text": text,
                                     "slide_title": "資金費率"})
        self.assertIsNotNone(spec)
        self.assertNotEqual(spec["chart_type"], "index_gauge")
        self.assertIn("資金費率", spec["title_zh"])
        self.assertEqual(spec["series"][0]["value"], -0.01)

    def test_fear_beat_still_gauge(self):
        text = "恐懼貪婪指數只有12，市場極度恐懼"
        spec = _chart_spec(extract_numbers(text),
                           {"text": text, "slide_title": "市場情緒"})
        self.assertEqual(spec["chart_type"], "index_gauge")
        self.assertEqual(spec["series"][0]["value"], 12.0)

    def test_grouping_splits_cross_slide_and_topic(self):
        dialogues = [("女", "資金費率貼地，槓桿很乾淨"),
                     ("男", "恐懼貪婪指數只有十二，情緒極度恐懼")]
        groups = _group_segments(dialogues, [3.0, 3.0], [1, 2])
        self.assertEqual(len(groups), 2)
        # 同 slide 跨主題也拆
        groups = _group_segments(dialogues, [3.0, 3.0], [1, 1])
        self.assertEqual(len(groups), 2)
        # 同 slide 同主題短句仍併幕
        same = [("女", "資金費率貼地"), ("男", "槓桿也很乾淨")]
        self.assertEqual(len(_group_segments(same, [3.0, 3.0], [1, 1])), 1)

    def test_plan_scene_funding_not_fear(self):
        scenes = plan_scenes(
            [{"speaker": "female", "duration_sec": 10.0,
              "slide_title": "資金費率",
              "text": "比特幣資金費率-0.01%，恐懼貪婪指數只有12"}],
            None)
        scene = scenes[0]
        spec = scene.get("chart_spec") or {}
        self.assertNotEqual(spec.get("chart_type"), "index_gauge")
        pres_pick = scene.get("presentation") or {}
        self.assertNotIn(pres_pick.get("chart_type"),
                         ("thermometer", "gauge_arc", "index_gauge"))


class TestOverlayDrawableOnly(unittest.TestCase):
    def test_choose_only_drawable_v2(self):
        # 46 項全可繪（21 非 v2 已補繪製）；歷史全是 v2 時
        # 非 v2 長期未用優先，不再被 v2 插隊餓死。
        hist = [{"combos": [f"{t}/overlay" for t in V2_TECHNIQUES]}]
        picks = choose_overlay_techniques(hist, count=3)
        self.assertTrue(all(not p.startswith("v2_") for p in picks),
                        picks)
        self.assertGreaterEqual(len(drawable_overlay_techniques()), 46)

    def test_non_v2_not_applied_pixel_verified(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "card.png")
            Image.new("RGB", (1920, 1080), (20, 30, 50)).save(path)
            before = open(path, "rb").read()
            self.assertFalse(apply_v2_overlay_png(
                path, ["not_a_technique"], {"slide_title": "x"}))
            self.assertEqual(open(path, "rb").read(), before)
            # 非 v2 技巧已補可見繪製，像素驗證通過才 applied
            self.assertTrue(apply_v2_overlay_png(
                path, ["full_frame_material"], {"slide_title": "x"}))
            self.assertNotEqual(open(path, "rb").read(), before)
            self.assertTrue(apply_v2_overlay_png(
                path, ["v2_banter_listener_badge"], {"slide_title": "x"}))
            self.assertNotEqual(open(path, "rb").read(), before)


class TestHostLayout(unittest.TestCase):
    def test_host_310_not_covering_subtitle(self):
        size, cat_x, dog_x, y = host_layout(1920, 1080)
        self.assertEqual(size, 310)
        self.assertLessEqual(y + size, 1080)
        # 日報字幕縮放後約 x 384..1536，主持在兩側不重疊
        self.assertLess(cat_x + size, 384)
        self.assertGreater(dog_x, 1536)


if __name__ == "__main__":
    unittest.main()


class TestOverlayAudit20261222(unittest.TestCase):
    """技巧審計：內容資格、無插隊/字母序、模擬分布、series 併入。"""

    def test_content_eligibility(self):
        from presentation_techniques import eligible_overlay_techniques
        funding = {"text": "比特幣資金費率-0.01%", "slide_title": "資金費率",
                   "speaker": "female", "scene_type": "chart",
                   "numbers": [{"label": "資金費率", "value": -0.01,
                                "display": "-0.01%"}]}
        eligible = eligible_overlay_techniques(scene=funding)
        self.assertNotIn("v2_fear_gauge", eligible)
        self.assertNotIn("v2_sol_etf_flows", eligible)
        self.assertNotIn("v2_laomo_desk", eligible)
        self.assertNotIn("v2_shorts_9x16_frame", eligible)
        self.assertNotIn("split_screen_compare", eligible)
        self.assertIn("fund_flow_particles", eligible)
        fear = {"text": "恐懼貪婪指數14", "slide_title": "市場情緒",
                "speaker": "female", "scene_type": "chart",
                "numbers": [{"label": "恐懼貪婪指數", "value": 14,
                             "display": "14"}]}
        self.assertIn("v2_fear_gauge",
                      eligible_overlay_techniques(scene=fear))

    def test_simulation_distribution_evidence(self):
        from presentation_techniques import simulate_overlay_rotation
        # 池只增不刪（Cycle8 後 54 項）：模擬集數隨池放大，斷言不放寬
        sim = simulate_overlay_rotation(episodes=60, per_episode=3)
        print(f"[overlay-sim] pool={sim['pool_size']} "
              f"covered={sim['covered']} min={sim['min_count']} "
              f"max={sim['max_count']} "
              f"adjacent_repeat={sim['adjacent_repeat_episodes']}")
        self.assertGreaterEqual(sim["pool_size"], 46)
        self.assertEqual(sim["covered"], sim["pool_size"])
        self.assertGreaterEqual(sim["min_count"], 1)
        self.assertLessEqual(sim["max_count"], 4)
        self.assertEqual(sim["adjacent_repeat_episodes"], 0)

    def test_all_46_draw_visible_pixels(self):
        from media.v2_overlay import (
            DRAWABLE_OVERLAY_TECHNIQUES, apply_v2_overlay_image,
            changed_pixel_count)
        scene = {"text": "恐懼貪婪指數14，ETF淨流出9.02億，"
                         "12月23日選擇權到期95億",
                 "slide_title": "市場情緒", "speaker": "female",
                 "numbers": [{"label": "恐懼貪婪指數", "value": 14,
                              "display": "14"}],
                 "presentation_spec": {"series": [
                     {"label": "ETF淨流出", "value": -9.02,
                      "display": "-9.02億"},
                     {"label": "選擇權到期", "value": 95,
                      "display": "95億", "time_label": "12月23日"}]}}
        for tech in DRAWABLE_OVERLAY_TECHNIQUES:
            img = Image.new("RGB", (1920, 1080), (20, 30, 50))
            out = apply_v2_overlay_image(img, tech, scene)
            self.assertGreater(changed_pixel_count(img, out), 500, tech)

    def test_series_merged_into_overlay(self):
        from media.v2_overlay import merged_scene_rows
        rows = merged_scene_rows({
            "numbers": [{"label": "恐懼貪婪指數", "value": 14,
                         "display": "14"}],
            "presentation_spec": {"series": [
                {"label": "ETF淨流出", "value": -9.02,
                 "display": "-9.02億"}]},
            "bignum_spec": {"title_zh": "選擇權到期", "value": 95,
                            "display": "95億"}})
        self.assertEqual(len(rows), 3)


class TestWholeAudit20261222(unittest.TestCase):
    """整片審計：覆蓋率閘門、事實符號/語意、標題、QA 未查。"""

    def test_coverage_gate_blocks_2_of_57(self):
        from media.scene_engine.verify import presentation_gate_reasons
        scenes = [{"scene_type": "video", "duration_sec": 10,
                   "asset_id": f"a{i}", "numbers": [{"value": 1}],
                   "presentation": None, "overlay_techniques": []}
                  for i in range(57)]
        scenes[0]["presentation"] = {"combo": "thermometer/full"}
        scenes[1]["presentation"] = {"combo": "bignum_cards/full"}
        reasons = presentation_gate_reasons(scenes, [])
        # 圖卡全刪 Mo 2026-12-25：不再要求技巧覆蓋
        self.assertFalse(any("visible_technique_coverage" in r
                             for r in reasons), reasons)
        self.assertFalse(any("data_scene_without_visible" in r
                             for r in reasons), reasons)

    def test_sign_and_semantic_labels(self):
        from media.meaning_gate import semantic_fact_reasons
        card = {"text": "老錢包把以太幣分到20個新地址，未確認出售",
                "text_spec": {"title": "比特幣選擇權選擇權到期",
                              "lines": ["以太幣淨流出 約1.52億美元",
                                        "比特幣跌幅 -4.39%"]}}
        reasons = semantic_fact_reasons(card)
        self.assertTrue(any("move_mislabeled_as_flow" in r
                            for r in reasons), reasons)
        self.assertTrue(any("sign_semantic_mismatch" in r
                            for r in reasons), reasons)
        self.assertTrue(any("repeated_phrase" in r for r in reasons),
                        reasons)

    def test_title_not_truncated_mid_number(self):
        from media.scene_engine.renderer import _text_spec
        title = "ETF一週：BTC出9.02億，ETH入4,783萬"
        spec = _text_spec({"numbers": []}, title)
        self.assertEqual(spec["title"], title)
        self.assertNotIn("入4,78", spec["title"].replace("4,783", ""))

    def test_thumbnail_sign_not_reversed(self):
        from media.main_renderer import script_market_numbers_tagged
        sdata = {"visual_slides": [{
            "title": "比特幣跌破4.5萬",
            "body": "比特幣44,826美元（24小時-4.39%），"
                    "恐懼貪婪指數14"}],
            "full_script": "比特幣跌4.39%，恐懼貪婪指數14"}
        _price, pct, _fng = script_market_numbers_tagged(sdata, {})
        self.assertEqual(pct.value, -4.39)

    def test_packaging_price_prefers_facts_over_intraday_high(self):
        # 2026-12-25：投影片標題「比特幣昨天衝到49,975美元」被誤抓
        # 成現價，縮圖/說明欄寫 $49,975 +0.00%，口播現價 48,346。
        from media.main_renderer import script_market_numbers_tagged
        sdata = {
            "visual_slides": [{
                "title": "比特幣昨天衝到49,975美元",
                "body": "比特幣昨天衝到49,975美元，現在48,346美元，"
                        "24小時漲約2.6%，恐懼與貪婪指數只有13"}],
            "full_script": "比特幣昨天衝到49,975美元，現在48,346美元",
            "facts": [
                {"entity": "BTC盤中最高價（OKX）", "value": 49975},
                {"entity": "BTC現價", "value": 48346},
                {"entity": "BTC 24小時漲幅", "value": 2.6},
            ],
        }
        price, pct, fng = script_market_numbers_tagged(sdata, {})
        self.assertEqual(price, 48346)
        self.assertEqual(pct.value, 2.6)
        self.assertEqual(fng, 13)
        # 無 facts 時正則也要跳過「衝到」高點，抓現價。
        sdata.pop("facts")
        price2, _pct2, _fng2 = script_market_numbers_tagged(sdata, {})
        self.assertEqual(price2, 48346)

    def test_packaging_price_rejects_mislabelled_altcoin_fact(self):
        # 2026-12-26：facts 把 Zcash 806 誤標 BTC現價，縮圖寫 BTC $806。
        from media.main_renderer import script_market_numbers_tagged
        sdata = {
            "visual_slides": [{
                "title": "衝50,705守不住",
                "body": "比特幣聖誕節衝到50,705美元，結果現在又退回"
                        "49,400美元，24小時漲約2.1%，恐懼與貪婪指數只有15；"
                        "Zcash現在約806美元"}],
            "full_script": "比特幣現在49,400美元，Zcash現在約806美元",
            "facts": [
                {"entity": "BTC現價", "value": 806},
                {"entity": "BTC 24小時漲幅", "value": 2.1},
            ],
        }
        price, pct, fng = script_market_numbers_tagged(sdata, {})
        self.assertEqual(price, 49400)
        self.assertEqual(fng, 15)

    def test_packaging_price_real_shape_btc_spot_yue_entity(self):
        # 2026-12-26 真實形狀：facts 實體是「BTC現價約」=49400（不是
        # 「BTC現價」），投影片 body 已被抽樣改寫、49,400 句被跳過，
        # 只剩 Zcash「現在約806美元」。精確比對漏認時包裝全寫 $806。
        from media.main_renderer import script_market_numbers_tagged
        from script_writer import align_packaging_market_data
        sdata = {
            "visual_slides": [{
                "title": "衝50,705守不住",
                "body": "Zcash現在約806美元，24小時漲約2.1%，"
                        "恐懼與貪婪指數只有15"}],
            "full_script": "比特幣聖誕節衝到50,705美元，現在退回"
                           "49,400美元，24小時漲約2.1%。"
                           "Zcash現在約806美元",
            "facts": [
                {"entity": "BTC盤中最高價（OKX）", "value": 50705},
                {"entity": "BTC現價約", "value": 49400},
                {"entity": "BTC結算價", "value": 49697},
                {"entity": "BTC 24小時漲幅", "value": 2.1},
                {"entity": "Zcash現價約", "value": 806},
            ],
        }
        price, pct, fng = script_market_numbers_tagged(sdata, {})
        self.assertEqual(price, 49400)
        self.assertEqual(pct.value, 2.1)
        self.assertEqual(fng, 15)
        aligned, ok = align_packaging_market_data(
            {"cur_p": "806", "btc_pct": 0.0}, sdata)
        self.assertTrue(ok)
        self.assertEqual(aligned["cur_p"], "49400")
        self.assertEqual(aligned["btc_pct"], 2.1)
        # 無 facts 時口播正則 fallback 同量級守衛：806 與全稿 BTC
        # 價位差 >25% 跳過，抓 49,400，不得拼出 $806。
        sdata.pop("facts")
        price2, _pct2, _fng2 = script_market_numbers_tagged(sdata, {})
        self.assertEqual(price2, 49400)

    def test_qa_not_checked_blocks_publish_ready(self):
        import json, tempfile, os
        from scripts.orchestrator import require_publish_ready
        report = {
            "pipeline": "daily", "technical_status": "passed",
            "publish_ready": True,
            "post_render_quality_status": "warning",
            "post_render_quality_audits": {"main": {
                "status": "warning", "dimension_count": 18,
                "passed_dimension_count": 4,
                "not_checked_dimensions": [
                    "narration_slide_content",
                    "rendered_scene_relevance",
                    "visual_design_readability"]}},
            "outputs": {"main": {"status": "passed"}},
        }
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "production_qa_report.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(report, f)
            with self.assertRaises(RuntimeError):
                require_publish_ready(path, pipeline="daily")
