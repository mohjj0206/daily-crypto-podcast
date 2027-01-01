import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts.demo_tutorial_gate import demo_tutorial_reasons, TECHNIQUES
from scripts.quality_gate import quality_gate_reasons, REQUIRED_CHECKS


def good():
    return {
        "line": "bitdog",
        "title": "給我12分鐘，搞懂平台幣暴跌",
        "duration_sec": 679,
        "demo_open": {"result_first_sec": 3,
                      "how_made_reveal": "先秀真截圖再揭露來源",
                      "paradox_question": "幣跌七成，交易所還能用嗎？",
                      "paradox_at_sec": 27, "agenda_at_sec": 35},
        "agenda": {"items": ["發生什麼事？", "還能用嗎？", "折抵划算嗎？"],
                   "progress_tracker": True,
                   "chapters_question_form": True},
        "claim_tests": [
            {"claim": "獎勵取消是主因", "test": "查官方公告時間對照價格",
             "flaw_or_limit": "公告前已有賣壓，不能全歸因",
             "source_label": "官方公告＋自己查核"},
            {"claim": "折抵省三成", "test": "用範例金額試算",
             "flaw_or_limit": "要先買幣、最低25顆",
             "source_label": "自己實測"},
            {"claim": "台幣有信託", "test": "查官網信託說明",
             "flaw_or_limit": "加密資產不在信託範圍",
             "source_label": "官方頁面"},
        ],
        "mnemonic": {"formula": "先看公告、再算折抵、最後決定去留",
                     "slots": ["先看公告", "再算折抵", "最後決定去留"],
                     "applied_example": "先看公告確認取消時程、再算折抵省多少、最後決定去留",
                     "repeated_at_end": True},
        "ranking_claim": True,
        "ranking_method": {"method": "盲測二選一", "sample": "10秒影片",
                           "date": "2026-12", "boundary": "分數暫定"},
        "comparison_claim": True,
        "comparison": {"rows": [{"criterion": "一次最長",
                                 "values": {"A": "30秒", "B": "未知"}}],
                       "source_date": "官方規格 2027-01-01 查核"},
        "verdict_label": {"personal_verdict": "我個人理解是管道還能用",
                          "labelled_as_opinion": True,
                          "after_evidence": True},
    }


def test_techniques_registered():
    assert [n for n, _ in TECHNIQUES] == [61, 62, 63, 64, 65, 66, 67]


def test_good_passes():
    assert demo_tutorial_reasons(good()) == []


def test_demo_first_required():
    ev = good(); ev["demo_open"]["result_first_sec"] = 45
    assert any("61" in r for r in demo_tutorial_reasons(ev))


def test_agenda_question_and_tracker():
    ev = good(); ev["agenda"]["items"] = ["背景", "分析", "結論"]
    ev["agenda"]["progress_tracker"] = False
    rs = demo_tutorial_reasons(ev)
    assert sum("62" in r for r in rs) >= 2


def test_claim_test_flaw_required():
    ev = good(); ev["claim_tests"][0]["flaw_or_limit"] = ""
    assert any("flaw_or_limit" in r for r in demo_tutorial_reasons(ev))
    ev = good(); ev["claim_tests"] = ev["claim_tests"][:2]
    assert any("63" in r for r in demo_tutorial_reasons(ev))


def test_mnemonic_slots_applied():
    ev = good(); ev["mnemonic"]["applied_example"] = "先看公告就好"
    assert any("64" in r for r in demo_tutorial_reasons(ev))
    ev = good(); del ev["mnemonic"]
    assert any("64" in r for r in demo_tutorial_reasons(ev))
    ev["mnemonic_exemption"] = "純數據線無操作公式"
    assert demo_tutorial_reasons(ev) == []


def test_ranking_method_required():
    ev = good(); del ev["ranking_method"]
    assert sum("65" in r for r in demo_tutorial_reasons(ev)) == 4
    ev = good(); del ev["ranking_claim"]
    assert any("ranking_claim" in r for r in demo_tutorial_reasons(ev))


def test_comparison_unknown_not_blank():
    ev = good(); ev["comparison"]["rows"][0]["values"]["B"] = ""
    assert any("未知" in r for r in demo_tutorial_reasons(ev))


def test_verdict_label_and_time_promise():
    ev = good(); ev["verdict_label"]["labelled_as_opinion"] = False
    assert any("67" in r for r in demo_tutorial_reasons(ev))
    ev = good(); ev["duration_sec"] = 800
    assert any("超承諾" in r for r in demo_tutorial_reasons(ev))


def test_quality_gate_reverifies_when_attached_not_required():
    # 不新增必含項（不干擾製作中/已排程影片），附證據才複驗
    assert "demo_tutorial" not in REQUIRED_CHECKS
    checks = {k: True for k in REQUIRED_CHECKS}
    base = {"self_score": 95, "line": "bitdog", "checks": checks}
    assert quality_gate_reasons(copy.deepcopy(base)) == []
    bad = copy.deepcopy(base)
    bad["demo_tutorial_evidence"] = {"line": "bitdog"}
    assert quality_gate_reasons(bad)
    ok = copy.deepcopy(base)
    ok["demo_tutorial_evidence"] = good()
    assert quality_gate_reasons(ok) == []
