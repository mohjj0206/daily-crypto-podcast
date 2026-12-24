"""scene_engine.planner：場景判斷與約束（占比/不連續/第一幕/降級/不重用）。"""
import json

from media.scene_engine.library import load_library
from media.scene_engine.planner import plan_episode, plan_scenes


def _library(tmp_path):
    scene_dir = tmp_path / "assets" / "scene_library"
    scene_dir.mkdir(parents=True)
    items = [
        {"id": "saylor_photo", "type": "photo", "file": "saylor.jpg",
         "title_zh": "塞勒", "keywords": ["塞勒"], "entities": ["塞勒"],
         "pinned": True, "license": "CC BY 2.0",
         "attribution_required": True, "credit_line": "Saylor"},
        {"id": "capitol_photo", "type": "photo", "file": "capitol.jpg",
         "title_zh": "國會大廈", "keywords": ["參議院"],
         "entities": ["參議院", "國會大廈"], "pinned": True},
        {"id": "btc_trading_video", "type": "video", "file": "trading.mp4",
         "title_zh": "比特幣交易", "keywords": ["比特幣交易", "交易螢幕"],
         "entities": ["比特幣交易"]},
        {"id": "eth_video", "type": "video", "file": "eth.mp4",
         "title_zh": "以太坊網路", "keywords": ["以太坊網路", "以太幣"],
         "entities": ["以太坊網路"]},
        {"id": "fed_photo", "type": "photo", "file": "fed.jpg",
         "title_zh": "聯準會", "keywords": ["聯準會"], "entities": ["聯準會"],
         "pinned": True},
    ]
    (scene_dir / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "items": items}, ensure_ascii=False),
        encoding="utf-8")
    return load_library(tmp_path)


def _seg(text, duration=10.0, speaker="female"):
    return {"speaker": speaker, "text": text, "duration_sec": duration}


def test_entity_hit_prefers_pinned_photo(tmp_path):
    scenes = plan_scenes([_seg("塞勒宣布再次增持比特幣")], _library(tmp_path))
    assert scenes[0]["scene_type"] == "photo"
    assert scenes[0]["asset_id"] == "saylor_photo"
    assert "entity_exact" in scenes[0]["reason"]


def test_data_dense_becomes_chart_with_semantic_series(tmp_path):
    scenes = plan_scenes(
        [_seg("塞勒增持比特幣"),
         _seg("比特幣47,995美元，24小時漲0.39%，以太幣1,478美元，漲0.98%")],
        _library(tmp_path))
    chart = scenes[1]
    assert chart["scene_type"] == "chart"
    spec = chart["chart_spec"]
    assert spec["chart_type"] == "price_change"
    by_label = {s["label"]: s for s in spec["series"]}
    # BTC 的漲幅不可寫成 ETH 的（前車之鑑）
    assert by_label["比特幣"]["pct"] == 0.39
    assert by_label["以太幣"]["pct"] == 0.98
    assert spec["source_note"]


def test_index_becomes_gauge_chart(tmp_path):
    scenes = plan_scenes(
        [_seg("塞勒增持比特幣"), _seg("恐懼貪婪指數只有7，市場極度恐懼")],
        _library(tmp_path))
    assert scenes[1]["scene_type"] == "chart"
    assert scenes[1]["chart_spec"]["chart_type"] == "index_gauge"
    assert scenes[1]["chart_spec"]["series"][0]["value"] == 7.0


def test_first_scene_must_be_real_material(tmp_path):
    result = plan_episode(
        [_seg("比特幣47,995美元，24小時漲0.39%，以太幣1,478美元，漲0.98%，"
              "比特幣交易熱絡"),
         _seg("聯準會官員談話")],
        _library(tmp_path))
    first = result["scenes"][0]
    assert first["scene_type"] in ("video", "photo")
    assert first["asset_id"]


def test_no_consecutive_charts_and_real_ratio(tmp_path):
    segments = [
        _seg("塞勒增持比特幣，比特幣交易量放大"),
        _seg("比特幣47,995美元漲0.39%，以太幣1,478美元漲0.98%，比特幣交易熱絡"),
        _seg("恐懼貪婪指數7，以太坊網路活動增加"),
        _seg("參議院以82票對14票通過，國會大廈外聚集群眾"),
        _seg("聯準會維持利率不變"),
        _seg("比特幣交易螢幕一片綠，以太坊網路升級完成"),
    ]
    result = plan_episode(segments, _library(tmp_path))
    scenes = result["scenes"]
    for prev, cur in zip(scenes, scenes[1:]):
        assert not (prev["scene_type"] == "chart"
                    and cur["scene_type"] == "chart")
        assert not (prev["asset_id"] and prev["asset_id"] == cur["asset_id"])
    assert result["stats"]["real_ratio"] >= 0.6
    assert all(s["reason"] for s in scenes)


def test_ratio_pass_converts_charts_back_to_material(tmp_path):
    # 幾乎每幕都數據密集，但都有未用過的素材可配：占比修正應把圖表
    # 改回素材（同一素材一集只用一次，不能靠重複同一素材衝占比）
    segments = [
        _seg("塞勒增持比特幣"),
        _seg("比特幣47,995美元漲0.39%，以太幣1,478美元漲0.98%，比特幣交易熱絡"),
        _seg("恐懼貪婪指數7，以太坊網路活動增加，以太幣質押創新高"),
        _seg("參議院以82票對14票通過，國會大廈外聚集群眾"),
        _seg("聯準會維持利率不變，比特幣交易螢幕一片綠"),
    ]
    result = plan_episode(segments, _library(tmp_path))
    assert result["stats"]["real_ratio"] >= 0.6
    assert result["stats"]["duplicate_asset_ids"] == []


def test_downgrade_without_library(tmp_path):
    scenes = plan_scenes(
        [_seg("機構買入超過100億美元"), _seg("市場氣氛謹慎")], None)
    assert scenes[0]["scene_type"] == "bignum"
    assert scenes[0]["bignum_spec"]["display"] == "超過 100 億美元"
    # 無素材降級在 planner 內定案為進呈現輪替的 bignum 文字卡，
    # 不再交給 renderer 改成白底關鍵數字卡（Mo 2026-12-15）。
    assert scenes[1]["scene_type"] == "bignum"
    assert scenes[1]["asset_id"] is None
    assert scenes[1]["needs_material"] is True
    assert scenes[1]["presentation"]
    assert scenes[0]["presentation"]


def test_reuse_cap_and_no_consecutive_reuse(tmp_path):
    segments = []
    for _ in range(3):
        segments.append(_seg("塞勒增持比特幣"))
        segments.append(_seg("聯準會官員談話"))
    result = plan_episode(segments, _library(tmp_path), max_reuse=2)
    usage = result["stats"]["asset_usage"]
    assert usage.get("saylor_photo", 0) <= 2
    scenes = result["scenes"]
    for prev, cur in zip(scenes, scenes[1:]):
        assert not (prev["asset_id"] and prev["asset_id"] == cur["asset_id"])


def test_single_impactful_number_bignum(tmp_path):
    scenes = plan_scenes(
        [_seg("塞勒增持比特幣"), _seg("全網爆倉金額高達25億美元")],
        _library(tmp_path))
    assert scenes[1]["scene_type"] == "bignum"
    assert scenes[1]["bignum_spec"]["display"] == "高達 25 億美元"


def test_same_asset_only_once_per_episode(tmp_path):
    # Mo 2026-12-15：同一支影片素材反覆出現非常不應該，一集只用一次。
    # 舊邏輯 max_reuse=3 會讓塞勒照片/交易影片各出現多次，本測試抓得到。
    segments = []
    for _ in range(4):
        segments.append(_seg("塞勒增持比特幣，比特幣交易量放大"))
        segments.append(_seg("聯準會官員談話，參議院召開聽證會"))
        segments.append(_seg("以太坊網路升級，以太幣價格上漲"))
    result = plan_episode(segments, _library(tmp_path))
    usage = result["stats"]["asset_usage"]
    assert usage, "應有素材被使用"
    assert all(count == 1 for count in usage.values()), usage
    assert result["stats"]["duplicate_asset_ids"] == []
    assert not any(v.startswith("duplicate_assets")
                   for v in result["violations"])
    asset_ids = [s["asset_id"] for s in result["scenes"] if s["asset_id"]]
    assert len(asset_ids) == len(set(asset_ids))


def test_entity_repeat_downgrades_instead_of_repeating_photo(tmp_path):
    # 同一人物被提多次：照片只上一次，後續幕改配其他素材或降級，
    # 不准同一張照片反覆出現。
    segments = [_seg("塞勒宣布增持比特幣"),
                _seg("塞勒說比特幣是數位黃金，機構買入超過100億美元"),
                _seg("塞勒再次受訪談比特幣財庫策略")]
    result = plan_episode(segments, _library(tmp_path))
    saylor_scenes = [s for s in result["scenes"]
                     if s["asset_id"] == "saylor_photo"]
    assert len(saylor_scenes) == 1


def test_asset_history_rotates_across_episodes(tmp_path):
    # 跨集輪替：昨天用過的素材今天降權，有替代時選沒用過的。
    history = [{"date": "2026-12-14",
                "asset_ids": ["btc_trading_video", "saylor_photo"]}]
    segments = [_seg("塞勒增持比特幣，聯準會官員也談比特幣交易"),
                _seg("參議院召開聽證會")]
    result = plan_episode(segments, _library(tmp_path),
                          asset_history=history)
    # 第一幕三個實體命中：塞勒/交易影片昨天用過降權，選聯準會照片
    assert result["scenes"][0]["asset_id"] == "fed_photo"


def test_verify_check_scene_plan_flags_duplicates():
    from media.scene_engine.verify import check_scene_plan
    scenes = [
        {"scene_type": "video", "asset_id": "a", "duration_sec": 10.0,
         "shown_numbers": [], "numbers": []},
        {"scene_type": "photo", "asset_id": "a", "duration_sec": 10.0,
         "shown_numbers": [], "numbers": []},
        {"scene_type": "chart", "asset_id": None, "duration_sec": 10.0,
         "shown_numbers": [], "numbers": []},
    ]
    check = check_scene_plan(scenes)
    assert check["duplicate_assets"] == ["a"]
    assert check["checks"]["no_duplicate_assets"] is False
    assert check["asset_usage"] == {"a": 2}


def test_source_note_audience_wording():
    # Mo 2026-12-15：畫面來源標籤不准出現內部語言。
    from media.scene_engine.planner import audience_source_note
    assert audience_source_note({}) == "幣圈報報整理"
    assert audience_source_note(
        {"source_note": "數字取自本集旁白"}) == "幣圈報報整理"
    assert audience_source_note(
        {"source_note": "CoinGecko"}) == "來源：CoinGecko"
    assert audience_source_note(
        {"source_note": "來源：美國勞工部"}) == "來源：美國勞工部"


def _library_items(tmp_path, items):
    scene_dir = tmp_path / "assets" / "scene_library"
    scene_dir.mkdir(parents=True)
    (scene_dir / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "items": items}, ensure_ascii=False),
        encoding="utf-8")
    return load_library(tmp_path)


def test_single_category_zero_keyword_asset_not_assigned(tmp_path):
    # 合理性（Mo 2026-12-24）：單類別重疊＋關鍵字零命中＝泛配
    # （紡織廠配 PCE 形狀，2026-12-23 scene28），降級圖卡不硬湊。
    lib = _library_items(tmp_path, [
        {"id": "saylor_photo", "type": "photo", "file": "saylor.jpg",
         "title_zh": "塞勒", "keywords": ["塞勒"], "entities": ["塞勒"],
         "pinned": True},
        {"id": "textile_factory", "type": "photo", "file": "textile.jpg",
         "title_zh": "紡織廠", "keywords": ["紡織廠", "織布機"],
         "entities": [], "categories": ["central_bank"]},
    ])
    result = plan_episode(
        [_seg("塞勒宣布再次增持比特幣", duration=30.0),
         _seg("今晚公布物價指數，市場屏息等待結果")], lib)
    assert result["scenes"][1]["asset_id"] != "textile_factory"


def test_two_category_zero_keyword_asset_still_assignable(tmp_path):
    # 零關鍵字但兩類別同主題重疊＝合理同主題 B-roll，不誤擋。
    lib = _library_items(tmp_path, [
        {"id": "saylor_photo", "type": "photo", "file": "saylor.jpg",
         "title_zh": "塞勒", "keywords": ["塞勒"], "entities": ["塞勒"],
         "pinned": True},
        {"id": "gov_building", "type": "photo", "file": "gov.jpg",
         "title_zh": "政府大樓", "keywords": ["石柱大樓"],
         "entities": [], "categories": ["central_bank", "regulation_us"]},
    ])
    result = plan_episode(
        [_seg("塞勒宣布再次增持比特幣"),
         _seg("今晚公布物價指數，委員會也同步開會討論")], lib)
    assert result["scenes"][1]["asset_id"] == "gov_building"
