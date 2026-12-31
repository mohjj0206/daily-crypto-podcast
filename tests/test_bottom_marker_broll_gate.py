import json,pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
def test_no_internal_markers():
    s=json.load(open(ROOT/"video_engine_v2/btc_eth_2027_bottom_script.json"))
    for b in s["beats"]:
        for m in ("[[冷笑話]]","[[鬥嘴]]","[[笑話梗]]"):
            assert m not in b["display_sub"]+b["tts"]+b["headline"], (b["id"],m)
def test_broll_no_banned_assets():
    s=json.load(open(ROOT/"video_engine_v2/btc_eth_2027_bottom_script.json"))
    for b in s["beats"]:
        a=str(b.get("photo") or b.get("video") or "")
        assert not any(x in a for x in ("book_cover","thumb_","_thumb","jerome_powell","vitalik_buterin","michael_saylor")), (b["id"],a)
