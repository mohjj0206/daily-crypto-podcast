import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from material_pool import (  # noqa: E402
    add_entry, material_pool_reasons, pick_assets, plan_subcuts,
    pool_entry_reasons, record_use)

ENTRY = {"id": "pool-001", "duration_s": 20.0, "dynamic": True,
         "semantic_tags": ["鑽石", "戒指", "珠寶店"],
         "subjects": ["戒指"], "emotion": "中性", "shot_type": "特寫",
         "source": "pixabay:example", "license": "Pixabay Content License"}


def cut(aid, start, dur=3.0, tags=("鑽石",), adur=20.0):
    return {"asset_id": aid, "asset_duration_s": adur, "start_s": start,
            "duration_s": dur, "dynamic": True, "tags": list(tags),
            "match_reason": "旁白講鑽石回收價"}


def good_evidence():
    scenes = []
    for i in range(1, 11):
        scenes.append({
            "scene": i, "kind": "material", "duration_s": 9.0,
            "narration_tags": ["鑽石"],
            "cuts": [cut(f"pool-{i:03d}", 0.0), cut(f"pool-{i:03d}", 5.0),
                     cut(f"pool-{i:03d}", 10.0)]})
    scenes.append({"scene": 11, "kind": "host", "duration_s": 8.0,
                   "cuts": [{"asset_id": "host-1", "duration_s": 8.0,
                             "dynamic": True, "tags": ["主持"]}]})
    return {"line": "bitdog", "scenes": scenes}


def test_pool_entry_requires_long_tagged_licensed():
    assert pool_entry_reasons(ENTRY) == []
    assert pool_entry_reasons({**ENTRY, "duration_s": 8})
    assert pool_entry_reasons({**ENTRY, "semantic_tags": ["鑽石"]})
    assert pool_entry_reasons({**ENTRY, "license": ""})
    assert pool_entry_reasons({**ENTRY, "dynamic": False})


def test_ledger_pick_cooldown_and_writeback():
    ledger = {"version": 1, "entries": []}
    add_entry(ledger, ENTRY)
    add_entry(ledger, {**ENTRY, "id": "pool-002",
                       "semantic_tags": ["湖景", "瀑布"]})
    with pytest.raises(ValueError):
        add_entry(ledger, ENTRY)
    picked = pick_assets(ledger, ["鑽石", "戒指"], today=date(2027, 1, 1))
    assert [e["id"] for _, e in picked] == ["pool-001"]
    record_use(ledger, ["pool-001"], today=date(2027, 1, 1))
    assert ledger["entries"][0]["use_count"] == 1
    # 14 天冷卻內不挑
    assert pick_assets(ledger, ["鑽石"], today=date(2027, 1, 10)) == []
    assert pick_assets(ledger, ["鑽石"], today=date(2027, 1, 20))
    with pytest.raises(ValueError):
        record_use(ledger, ["nope"])


def test_plan_subcuts_non_overlapping():
    w = plan_subcuts(9.0, 20.0)
    assert len(w) == 3
    assert all(w[i]["start_s"] + w[i]["duration_s"] < w[i + 1]["start_s"]
               for i in range(2))
    assert len(plan_subcuts(8.0, 20.0)) == 2
    with pytest.raises(ValueError):
        plan_subcuts(9.0, 8.0)          # 素材太短，禁止循環湊切
    with pytest.raises(ValueError):
        plan_subcuts(13.5, 12.0)        # 視窗放不下


def test_good_evidence_passes():
    assert material_pool_reasons(good_evidence()) == []


def test_diamond_trial_failure_mode_blocked():
    # 鑽石試作卡點重現：10 秒一幕一刀、短片段循環、語意弱
    scenes = [{"scene": i, "kind": "material", "duration_s": 10.0,
               "narration_tags": ["鑽石"],
               "cuts": [cut("short-1", 0.0, dur=10.0,
                            tags=("湖景",), adur=6.0)]}
              for i in range(1, 6)]
    # 補上對位理由拿掉，確保語意檢查也觸發
    for s in scenes:
        s["cuts"][0]["match_reason"] = ""
    reasons = material_pool_reasons({"scenes": scenes})
    text = "；".join(reasons)
    assert "2-3 切" in text
    assert "單切" in text
    assert "重複出現" in text
    assert "語意弱" in text or "無交集" in text
    assert "平均每切" in text


def test_asset_scene_cap_and_exempt_reason():
    ev = good_evidence()
    for s in ev["scenes"][:3]:
        for c in s["cuts"]:
            c["asset_id"] = "pool-001"
        s["cuts"][1]["start_s"] = 5.0 + s["scene"]  # 不同視窗仍超幕數上限
    assert any("幕上限" in r for r in material_pool_reasons(ev))
    ev2 = good_evidence()
    ev2["scenes"].append({"scene": 12, "kind": "evidence",
                          "duration_s": 10.0,
                          "cuts": [{"asset_id": "shot-1", "duration_s": 10.0,
                                    "dynamic": False, "tags": ["截圖"]}]})
    assert any("exempt_reason" in r for r in material_pool_reasons(ev2))
    ev2["scenes"][-1]["exempt_reason"] = "官方截圖證據幕"
    assert material_pool_reasons(ev2) == []


def test_fail_closed():
    assert material_pool_reasons(None)
    assert material_pool_reasons({})
    assert material_pool_reasons({"scenes": []})
