import copy, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from scripts.storytelling_presentation_gate import (
    TECHNIQUES, storytelling_reasons)

GOOD = {
    "thesis": "星星多不等於適合你，只裝把一件事做好的",
    "title": {"conflict": "51萬顆星", "verdict": "我叫你別裝",
              "scope": 30, "payoff": 9},
    "segments": [
        {"name": "工具A", "verdict": "先做", "tested": "親自查證",
         "scene": "寫報告前先過一遍", "cost": "每天省10分鐘",
         "caveat": "價格要自己核對"},
        {"name": "工具B", "verdict": "先跳過", "tested": "僅引用",
         "scene": "想全自動公司", "cost": "每月訂閱費約600元",
         "caveat": "權限太大先隔離"},
        {"name": "工具C", "verdict": "先觀察", "tested": "未親測",
         "scene": "偶爾修圖", "cost": "省下每月約300元月費",
         "caveat": "去背邊緣要手修"},
    ],
    "negative_list": ["不用一次全裝", "不用追星星數"],
    "single_choice": {"audience": "不會寫程式", "pick": "先看人生指南",
                      "reason": "不用安裝"},
    "quantified": "每天省10分鐘，一年約60小時",
    "inversion": "前5名有4個先放著，值得的反而排名靠後",
}

def test_good_passes():
    assert storytelling_reasons(copy.deepcopy(GOOD), line="weekly") == []

def test_empty_blocked():
    assert storytelling_reasons(None)
    assert storytelling_reasons({})

def test_no_thesis_blocked():
    e = copy.deepcopy(GOOD); e["thesis"] = ""
    assert any("thesis" in r for r in storytelling_reasons(e))

def test_title_no_verdict_blocked():
    e = copy.deepcopy(GOOD); e["title"]["verdict"] = ""
    assert any("verdict" in r for r in storytelling_reasons(e))

def test_same_verdict_blocked():
    e = copy.deepcopy(GOOD)
    for s in e["segments"]: s["verdict"] = "先做"
    assert any("同級" in r for r in storytelling_reasons(e))

def test_missing_tested_cost_caveat_blocked():
    e = copy.deepcopy(GOOD)
    e["segments"][0]["tested"] = ""; e["segments"][1]["cost"] = "很貴"
    e["segments"][2]["caveat"] = ""
    rs = storytelling_reasons(e)
    assert any("親測" in r for r in rs)
    assert any("成本帳" in r for r in rs)
    assert any("caveat" in r for r in rs)

def test_missing_negative_single_quantified_inversion_blocked():
    e = copy.deepcopy(GOOD)
    e["negative_list"] = []; e["single_choice"] = {}
    e["quantified"] = "省很多"; e["inversion"] = ""
    rs = storytelling_reasons(e)
    assert len(rs) >= 4

def test_shorts_single_segment_ok():
    e = copy.deepcopy(GOOD); e["segments"] = e["segments"][:1]
    e["inversion"] = ""
    assert storytelling_reasons(e, line="shorts") == []

def test_techniques_registered():
    assert [t["id"] for t in TECHNIQUES] == list(range(41, 49))
    assert all(t["lines"] for t in TECHNIQUES)
