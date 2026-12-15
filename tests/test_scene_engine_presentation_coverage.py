"""版型多樣性回歸（Mo 2026-12-15 全新日報驗收）。

run 49445020245 證據：45 幕、bignum 21 幕、真實素材占比 39.17%，
27 個 chart/bignum 幕只有 8 幕有 presentation combo，19 幕降級
bignum 無 value、presentation=None，反覆白底「關鍵數字」卡。
本檔用同劇本段落（tests/fixtures/daily_2026_12_15_segments.json，
取自該 run 的 scene_plan）+ 真實素材庫驗證修復：
presentation 覆蓋率 100%、distinct combos >=10、真實占比 >=60%、
素材零重複、連續卡 <=2、白底單一版型 <=1。
"""
import json
import unittest
from pathlib import Path

from media.scene_engine.library import load_library
from media.scene_engine.planner import plan_episode
from media.scene_engine.verify import check_scene_plan

ROOT = Path(__file__).resolve().parent.parent


def _regression_plan():
    fixture = json.loads(
        (ROOT / "tests/fixtures/daily_2026_12_15_segments.json")
        .read_text(encoding="utf-8"))
    library = load_library(ROOT / "assets/scene_library")
    history = json.loads(
        (ROOT / "assets/presentation_history.json").read_text(
            encoding="utf-8"))
    return plan_episode(fixture["segments"], library,
                        presentation_history=history)



class PresentationCoverageTests(unittest.TestCase):
    def test_fresh_daily_2026_12_15_presentation_diversity(self):
        result = _regression_plan()
        scenes, stats = result["scenes"], result["stats"]
        cards = [s for s in scenes if s["scene_type"] in ("chart", "bignum")]
        assert cards, "應有 chart/bignum 幕"
        # 1. 所有 chart/bignum 幕都進呈現輪替（含無 value 降級幕）
        assert stats["presentation_coverage"] == 1.0, result["violations"]
        assert all(s.get("presentation") for s in cards)
        # 同集組合不重複、distinct combos >=10、白底單一版型 <=1
        combos = [s["presentation"]["combo"] for s in cards]
        assert len(combos) == len(set(combos)), combos
        assert stats["distinct_presentation_combos"] >= 10, combos
        assert stats["plain_bignum_count"] <= 1
        # 連續幕版型明顯不同（相鄰卡幕 chart_type 不同）
        for prev, cur in zip(scenes, scenes[1:]):
            if prev.get("presentation") and cur.get("presentation"):
                assert (prev["presentation"]["chart_type"]
                        != cur["presentation"]["chart_type"]), (
                            prev["index"], cur["index"], combos)
        # 2. 真實素材占比 >=60%，素材零重複
        assert stats["real_ratio"] >= 0.6, (
            stats["real_ratio"], result["violations"])
        assert stats["duplicate_asset_ids"] == []
        asset_ids = [s["asset_id"] for s in scenes if s["asset_id"]]
        assert len(asset_ids) == len(set(asset_ids))
        # 3. 連續 chart/bignum 不得 3 幕以上
        run = max_run = 0
        for s in scenes:
            run = run + 1 if s["scene_type"] in ("chart", "bignum") else 0
            max_run = max(max_run, run)
        summary = [(s["index"], s["scene_type"], s["asset_id"],
                    s["reason"][:60]) for s in scenes]
        assert max_run <= 2, (result["violations"], summary)
        # verify 層同步檢查
        check = check_scene_plan(scenes)
        assert check["checks"]["real_material_ge_60pct"]
        assert check["checks"]["presentation_coverage_100pct"]
        assert check["checks"]["presentation_combos_distinct"]
        assert check["checks"]["plain_bignum_le_1"]
        assert check["checks"]["max_consecutive_card_run_le_2"]
        assert check["checks"]["no_duplicate_assets"]


    def test_text_only_downgrade_enters_presentation_rotation(self):
        # 無數字、無素材的抽象旁白：降級文字卡也要有 presentation，
        # spec 用分鏡標題＋旁白重點，不編數字。
        segments = [
            {"speaker": "female", "duration_sec": 10.0, "slide": 1,
             "slide_title": "先防守，再談反彈",
             "text": "今日結論先防守，價格守不住的時候，活下來比猜底重要。"},
            {"speaker": "male", "duration_sec": 10.0, "slide": 1,
             "slide_title": "先防守，再談反彈",
             "text": "我們的原則不變，市場越恐懼，我們越要冷靜面對。"},
        ]
        result = plan_episode(segments, None)
        for scene in result["scenes"]:
            assert scene["scene_type"] == "bignum"
            assert scene["presentation"], scene
            spec = scene["presentation_spec"]
            assert spec["kind_hint"] == "text"
            assert all(item["value"] is None for item in spec["series"])
        combos = [s["presentation"]["combo"] for s in result["scenes"]]
        assert len(set(combos)) == len(combos)


    def test_category_match_uses_unused_library_before_downgrade(self):
        # 抽象旁白無具體關鍵字，但同主題類別有未用素材：應配素材，
        # 不是降級卡（素材庫未用完前不大量降級）。
        library = load_library(ROOT / "assets/scene_library")
        segments = [
            {"speaker": "female", "duration_sec": 10.0, "slide": 1,
             "slide_title": "利率週行事曆",
             "text": "本週是利率週，週四歐英央行、週五日本央行的口氣都要看。"},
            {"speaker": "male", "duration_sec": 10.0, "slide": 2,
             "slide_title": "三條均線全在頭上",
             "text": "結論是短線超賣、中長線空頭排列，反彈先當反彈看。"},
        ]
        result = plan_episode(segments, library)
        assert all(s["asset_id"] for s in result["scenes"]), result["scenes"]


    def test_violations_listed_when_constraints_cannot_be_met(self):
        # 無素材庫、連續抽象幕：約束失敗必須明列 violations，
        # 不得假裝通過；但 presentation 覆蓋仍須 100%。
        segments = [
            {"speaker": "female", "duration_sec": 10.0, "slide": i,
             "slide_title": f"分鏡 {i}", "text": text}
            for i, text in enumerate([
                "今天先講結論，市場氣氛謹慎，大家先冷靜。",
                "接著看結構變化，傳統市場的界線越來越模糊。",
                "最後提醒紀律，價格沒站穩就不要急著加碼。",
                "明天同一時間，再陪你把訊號看清楚。",
            ], 1)]
        result = plan_episode(segments, None)
        assert any(v.startswith("consecutive_chart_run")
                   for v in result["violations"]), result["violations"]
        assert any(v.startswith("real_ratio_below_min")
                   for v in result["violations"]), result["violations"]
        assert result["stats"]["presentation_coverage"] == 1.0


if __name__ == "__main__":
    unittest.main()
