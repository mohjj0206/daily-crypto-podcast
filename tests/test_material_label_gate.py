import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from material_label_gate import material_label_reasons as R

def ev(*scenes): return {"scenes": list(scenes)}

def test_cited_illustrative_ok():
    assert R(ev({"scene":1,"kind":"cited_clip","label":"Credit:紅紅不挑食 示意影片",
                 "source":"抖音@紅紅不挑食","evidence_claim":False})) == []

def test_cited_missing_credit_blocked():
    assert R(ev({"scene":1,"kind":"cited_clip","label":"示意影片",
                 "source":"x","evidence_claim":False}))

def test_ai_as_evidence_blocked():
    assert R(ev({"scene":2,"kind":"ai_generated","label":"AI示意影片",
                 "evidence_claim":True}))
    assert R(ev({"scene":2,"kind":"ai_generated","label":"",
                 "evidence_claim":False}))

def test_evidence_screenshot_rules():
    assert R(ev({"scene":3,"kind":"evidence_screenshot",
                 "label":"資料來源：MAX公告 2026-12-15","source":"MAX",
                 "evidence_claim":True})) == []
    assert R(ev({"scene":3,"kind":"evidence_screenshot","label":"示意圖片",
                 "source":"MAX","evidence_claim":True}))

def test_illustrative_label_required():
    assert R(ev({"scene":4,"kind":"illustrative_video","label":"",
                 "evidence_claim":False}))
    assert R(ev({"scene":4,"kind":"illustrative_image","label":"示意圖片",
                 "evidence_claim":False})) == []
