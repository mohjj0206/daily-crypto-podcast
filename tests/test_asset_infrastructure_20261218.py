"""素材基礎建設測試：中英文標籤/素材ID/影片ID/使用帳本。"""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from media.asset_tags import enrich_record, chinese_hit, asset_id_for
from media import video_registry as vr

def test_bilingual_tags_and_asset_id():
    r = enrich_record({"provider": "Pixabay", "media_type": "video",
        "orientation": "vertical", "sha256": "a" * 64,
        "search_query": "bitcoin mining farm", "tags": "bitcoin, mining",
        "title": "bitcoin mining"})
    assert "比特幣" in r["tags_zh"] and "礦場" in r["tags_zh"] and "直式" in r["tags_zh"]
    assert "bitcoin" in r["tags_en"]
    assert r["asset_id"].startswith("AST-PX-")
    assert asset_id_for(r) == r["asset_id"]  # 穩定
    assert chinese_hit(r, "比特幣挖礦成本上升")

def test_central_bank_phrase():
    r = enrich_record({"provider": "Wikimedia Commons", "media_type": "image",
        "orientation": "horizontal", "asset_key": "k1",
        "search_query": "European Central Bank building", "tags": "", "title": ""})
    assert "歐洲央行" in r["tags_zh"] and r["asset_id"].startswith("AST-WC-")

def test_video_registry_and_ledger():
    with tempfile.TemporaryDirectory() as d:
        reg = os.path.join(d, "reg.json"); led = os.path.join(d, "led.json")
        v1 = vr.register_video("daily", "日報A", "yt1", date="20261218", registry_path=reg)
        v2 = vr.register_video("shorts", "短片B", "yt2", date="20261218", registry_path=reg)
        assert v1 == "VID-20261218-DAILY-001" and v2 == "VID-20261218-SHORT-001"
        assert vr.register_video("daily", "日報A", "yt1", registry_path=reg) == v1
        vr.record_asset_usage("AST-PX-aaa", v1, "daily", led)
        vr.record_asset_usage("AST-PX-aaa", v2, "shorts", led)
        vr.record_asset_usage("AST-PX-bbb", v1, "daily", led)
        a = vr.analyze(led, ["AST-PX-aaa", "AST-PX-bbb", "AST-PX-ccc"])
        assert a["most_used"][0] == ("AST-PX-aaa", 2)
        assert "AST-PX-aaa" in a["shared_assets"]
        assert a["unused_assets"] == ["AST-PX-ccc"]
