import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts.monetization_authenticity_gate import (
    monetization_reasons, text_similarity)

GOOD = {
    "channel_review": {"reviewed_episode_count": 8,
                       "distinct_value_confirmed": True,
                       "mass_production_risk": "low"},
    "similarity": {"recent_scripts": ["完全不同的舊劇本講比特幣歷史"],
                   "recent_titles": ["舊標題講冷錢包"],
                   "content_structure_repeated_count": 1},
    "transformation": {"uses_third_party": True,
                       "license_or_permission": "官方截圖合理使用+來源標示",
                       "transformation": "原創查核解說與判別步驟重組",
                       "original_commentary_ratio": 0.8},
    "originality": {"original_script": True,
                    "own_viewpoint": "判別句：台電簡訊不會附連結",
                    "single_source_paraphrase": False, "source_count": 3},
    "production_evidence": {"script": "ep/script.json", "sources": "ep/sources.md",
                            "shot_plan_or_project": "ep/shot_plan.json",
                            "review_evidence": "ep/review-evidence.md",
                            "retained": True},
    "policy_refs": [{"source": "YouTube Help 官方頁", "date": "2026-12-01",
                     "checked_at": "2026-12-31"}],
}
TITLE = "假台電簡訊是詐騙嗎？認明111"
SCRIPT = "收到台電簡訊先看有沒有連結，官方不會附連結繳費。"

def test_good_passes():
    assert monetization_reasons(GOOD, TITLE, SCRIPT) == []

def test_missing_evidence_blocked():
    assert monetization_reasons(None, TITLE, SCRIPT)
    assert monetization_reasons({}, TITLE, SCRIPT)

def test_channel_level_required():
    import copy; e = copy.deepcopy(GOOD)
    e["channel_review"]["reviewed_episode_count"] = 1
    assert any("頻道級" in x for x in monetization_reasons(e, TITLE, SCRIPT))

def test_similar_script_blocked():
    import copy; e = copy.deepcopy(GOOD)
    e["similarity"]["recent_scripts"] = [SCRIPT]
    assert any("相似度" in x for x in monetization_reasons(e, TITLE, SCRIPT))
    assert text_similarity(SCRIPT, SCRIPT) == 1.0

def test_license_without_transformation_blocked():
    import copy; e = copy.deepcopy(GOOD)
    e["transformation"]["transformation"] = ""
    e["transformation"]["original_commentary_ratio"] = 0.1
    rs = monetization_reasons(e, TITLE, SCRIPT)
    assert any("轉化" in x for x in rs)

def test_sensational_and_fake_expert_blocked():
    rs = monetization_reasons(GOOD, "保證賺！專家說必漲", SCRIPT)
    assert any("煽情" in x for x in rs) and any("專家" in x for x in rs)

def test_policy_ref_needs_date_source_fresh():
    import copy; e = copy.deepcopy(GOOD)
    e["policy_refs"] = [{"source": "", "checked_at": "2020-01-01"}]
    rs = monetization_reasons(e, TITLE, SCRIPT)
    assert any("政策" in x for x in rs)

def test_production_evidence_required():
    import copy; e = copy.deepcopy(GOOD)
    e["production_evidence"] = {}
    assert any("製作證據" in x for x in monetization_reasons(e, TITLE, SCRIPT))
