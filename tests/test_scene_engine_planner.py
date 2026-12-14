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
    # 幾乎每幕都數據密集，但都有素材可配：占比修正應把圖表改回素材
    segments = [_seg("塞勒增持比特幣")] + [
        _seg("比特幣47,995美元漲0.39%，以太幣1,478美元漲0.98%，比特幣交易熱絡")
        for _ in range(4)
    ]
    result = plan_episode(segments, _library(tmp_path))
    assert result["stats"]["real_ratio"] >= 0.6


def test_downgrade_without_library(tmp_path):
    scenes = plan_scenes(
        [_seg("機構買入超過100億美元"), _seg("市場氣氛謹慎")], None)
    assert scenes[0]["scene_type"] == "bignum"
    assert scenes[0]["bignum_spec"]["display"] == "超過 100 億美元"
    assert scenes[1]["scene_type"] == "photo"
    assert scenes[1]["asset_id"] is None
    assert scenes[1]["needs_material"] is True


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
