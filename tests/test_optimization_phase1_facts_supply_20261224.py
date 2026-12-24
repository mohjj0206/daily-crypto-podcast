"""優化第一階段 explicit facts 供給鏈（2026-12-24 下午審計）。

背景：上午合併後首支實跑 render 51537197729 的 [FactReport]
origin 全是 semantic_numbers（同源對照），explicit facts 無生產
供給者。本批接通：brief prompt 要求 facts -> _normalize_facts
正規化 -> script result/cache -> renderer segment -> planner
report origin=explicit_facts。report 模式不變，永不擋出片；
facts 缺失/形狀不對一律退回既有路徑。
"""
import json
import pathlib

from media.fact_consistency import facts_from_cache_script, report_for_chart_spec
from scripts.brief import _normalize_facts, _parse_editorial_brief

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_normalize_facts_keeps_verified_shape():
    out = _normalize_facts([
        {"value": 10, "entity": "恐懼貪婪指數", "period": "2026-12-24",
         "source": "alternative.me", "kind": "index"},
        {"value": "-4500", "entity": "Bitwise", "period": "2026-12-22",
         "unit": "萬美元", "sign": -1, "kind": "amount_usd"},
    ])
    assert len(out) == 2
    assert out[0]["entity"] == "恐懼貪婪指數" and out[0]["value"] == 10
    assert out[1]["value"] == -4500.0 and out[1]["sign"] == -1
    # 缺欄位標 unknown，不編造
    assert out[1]["source"] == "unknown"


def test_normalize_facts_drops_unusable_and_dedupes():
    out = _normalize_facts([
        {"value": "不是數字", "entity": "X"},
        {"entity": "無值"},
        "not-a-dict",
        {"value": 3.4, "entity": "核心PCE", "period": "2026-11",
         "sign": 7, "kind": "percent_change",
         "published_period": "2026-12"},
        {"value": 3.4, "entity": "核心PCE", "period": "2026-11"},
    ])
    assert len(out) == 1
    assert out[0]["sign"] == 0  # 非法 sign 歸零，不猜方向
    assert out[0]["published_period"] == "2026-12"
    assert _normalize_facts(None) == []
    assert _normalize_facts("facts") == []


def test_parse_editorial_brief_carries_facts():
    raw = json.dumps({
        "title": "測試標題", "editorial_lead": "主軸",
        "facts": [{"value": 47120, "entity": "比特幣",
                   "period": "2026-12-24", "unit": "美元",
                   "kind": "price_usd"}],
    }, ensure_ascii=False)
    brief = _parse_editorial_brief(raw, {}, 14)
    assert brief["facts"][0]["entity"] == "比特幣"
    # 模型沒輸出 facts 時為空清單，不擋寫稿
    brief2 = _parse_editorial_brief(
        json.dumps({"title": "t", "editorial_lead": "l"}), {}, 14)
    assert brief2["facts"] == []


def test_explicit_facts_reach_report_and_cache():
    facts = _normalize_facts([
        {"value": 10, "entity": "恐懼貪婪指數", "period": "2026-12-24",
         "kind": "index"}])
    spec = {"series": [{"label": "恐懼貪婪指數", "display": "10",
                        "value": 10}]}
    report = report_for_chart_spec(spec, [], {"facts": facts})
    assert report["origin"] == "explicit_facts"
    assert report["checked"] == 1 and report["reasons"] == []
    assert report["blocking"] is False
    cache_out = facts_from_cache_script(
        {"facts": facts, "visual_slides": [{"title": "t"}]})
    assert cache_out["origin"] == "explicit_facts"
    assert cache_out["unknowns"] == []


def test_direction_reason_carries_label_for_diagnosis():
    # 實跑 log 只有 label_direction_word_vs_sign:pair[0] 無法判讀；
    # 理由必須帶標籤文字。
    facts = [{"value": 3.6, "entity": "比特幣", "period": "24H",
              "unit": "%", "sign": 1, "kind": "percent_change"}]
    spec = {"series": [{"label": "BTC跌幅", "display": "+3.6%",
                        "value": 3.6}]}
    report = report_for_chart_spec(spec, [], {"facts": facts})
    joined = " ".join(report["reasons"])
    assert "label_direction_word_vs_sign" in joined
    assert "BTC跌幅" in joined


def test_supply_chain_wiring_present():
    writer = (ROOT / "script_writer.py").read_text(encoding="utf-8")
    assert "建立 facts" in writer
    assert '"facts": editorial_brief.get("facts")' in writer
    renderer = (ROOT / "media/scene_engine/renderer.py").read_text(
        encoding="utf-8")
    assert 'group["facts"] = sdata["facts"]' in renderer
