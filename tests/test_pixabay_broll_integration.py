"""Hub §30-108~110 Pixabay收集 x B-roll skill結合測試。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts import broll_skill as bs
from media.asset_tags import derive_tags

def test_multilingual_variants_order():
    v = bs.multilingual_variants("bitcoin mining farm", ["比特幣 礦場", "ビットコイン マイニング"])
    assert v[0] == "bitcoin mining farm" and "比特幣 礦場" in v and len(v) <= 4

def test_collector_metadata_broad_and_scored():
    m = bs.collector_metadata("bitcoin mining farm", "bitcoin, mining, farm, machines", "Bitcoin and mining")
    assert "比特幣" in m["subjects"] and m["score"] >= 2
    assert {"zh", "en", "ja"} <= set(m["search_keywords"])
    assert "ビットコイン" in m["broad_tags"] and "比特幣" in m["broad_tags"]

def test_broad_tags_do_not_inflate_unrelated():
    m = bs.collector_metadata("diamond ring", "lake, waterfall, scenery", "Life metaphors")
    assert m["parts"]["subject"] == 0 and m["score"] <= 2

def test_keywords_file_multilingual():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "assets", "pixabay_video_keywords.json")
    d = json.load(open(p, encoding="utf-8"))
    assert all(g.get("queries_zh") and g.get("queries_ja") for g in d["groups"])

def test_asset_tags_use_broll_metadata():
    rec = {"media_type": "video", "orientation": "horizontal", "provider": "Pixabay",
           "broll": bs.collector_metadata("taipei semiconductor factory",
                                          "taipei, semiconductor, factory", "Taiwan scenes")}
    en, zh = derive_tags(rec)
    assert "半導體" in zh and "台北" in zh and "semiconductor" in en

if __name__ == "__main__":
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_"):
            fn(); print("PASS", name)
