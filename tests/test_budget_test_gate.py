import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.budget_test_gate import TECHNIQUES, budget_test_reasons


def good():
    return {
        "line": "bitdog",
        "budget_ledger": {
            "total": 120, "unit": "秒",
            "entries": [
                {"label": "動作片", "cost": 10, "balance_after": 110},
                {"label": "廣告含重做", "cost": 30, "balance_after": 80},
                {"label": "短劇含重做", "cost": 42, "balance_after": 38},
            ],
            "counting_boundary": "只算成品那一輪，練習用了兩個帳號先講明",
            "redo_cost_included": True,
        },
        "limit_test": {
            "official_undisclosed": True, "measured_total": 121,
            "limit_screen_shown": True, "labelled_as_measured": True,
            "cross_check": "他人實測差不多",
            "meter_warning": "官方用量混算會誤導，自己記帳",
        },
        "second_by_second": [
            {"range": "0-2秒", "event": "閃過第一拳踢飛"},
            {"range": "2-4秒", "event": "過肩摔"},
            {"range": "4-7秒", "event": "車子爆炸慢動作"},
        ],
        "image_first": {
            "cheap_first": "先做圖改到滿意再做影片",
            "preserve_list": ["臉", "髮型", "衣服", "姿勢"],
            "change_list": ["背景條紋", "補紅豆沙"],
            "reference_roles": [
                {"image": "海報", "controls": "人與畫風"},
                {"image": "商品照", "controls": "商品長相"},
            ],
        },
        "one_line_one_shot": {
            "shots": 7, "character_refs": True,
            "gaze_screen_direction": True,
            "voice_spec_repeated": True, "mouth_close": True,
        },
        "failure_showcase": [
            {"discarded": "草莓連葉包進大福", "pinpoint": "逐條寫哪幾秒哪裡不對",
             "fix": "第二支修正", "tradeoff_verdict": "重做，理由是商品錯誤"},
            {"discarded": "過肩摔變推人撞箱", "pinpoint": "2-4秒動作不符",
             "fix": "不改", "tradeoff_verdict": "接受，畫面順看得懂省預算"},
        ],
        "scenario_anchor": {"abstract_banned": "自然一點",
                            "scenario": "很隨口很小聲，像跟朋友要一根菸"},
        "use_case_ending": [
            {"use": "想做熱鬧畫面", "formula": "照秒數寫"},
            {"use": "想賣東西", "formula": "先把圖改到滿意"},
            {"use": "想講故事", "formula": "一句台詞一鏡頭"},
        ],
    }


def test_techniques_registered_68_74():
    assert [n for n, _ in TECHNIQUES] == list(range(68, 75))


def test_good_evidence_passes():
    assert budget_test_reasons(good()) == []


def test_ledger_arithmetic_checked():
    ev = good()
    ev["budget_ledger"]["entries"][1]["balance_after"] = 90
    assert any("算術" in r for r in budget_test_reasons(ev))


def test_missing_boundary_and_redo_blocked():
    ev = good()
    ev["budget_ledger"]["counting_boundary"] = ""
    ev["budget_ledger"]["redo_cost_included"] = False
    reasons = budget_test_reasons(ev)
    assert any("counting_boundary" in r for r in reasons)
    assert any("redo_cost_included" in r for r in reasons)


def test_limit_test_requires_screen_and_label():
    ev = good()
    ev["limit_test"]["limit_screen_shown"] = False
    ev["limit_test"]["labelled_as_measured"] = False
    reasons = budget_test_reasons(ev)
    assert any("limit_screen_shown" in r for r in reasons)
    assert any("labelled_as_measured" in r for r in reasons)


def test_exemptions_need_reason():
    ev = good()
    del ev["limit_test"]
    del ev["one_line_one_shot"]
    reasons = budget_test_reasons(ev)
    assert any("limit_test_exemption" in r for r in reasons)
    assert any("one_line_exemption" in r for r in reasons)
    ev["limit_test_exemption"] = "本題無官方額度"
    ev["one_line_exemption"] = "本集無對話"
    assert budget_test_reasons(ev) == []


def test_preserve_list_and_roles_required():
    ev = good()
    ev["image_first"]["preserve_list"] = ["臉"]
    ev["image_first"]["reference_roles"] = [{"image": "海報", "controls": ""}]
    reasons = budget_test_reasons(ev)
    assert any("preserve_list" in r for r in reasons)
    assert any("reference_roles" in r for r in reasons)


def test_continuity_three_cares():
    ev = good()
    ev["one_line_one_shot"]["gaze_screen_direction"] = False
    ev["one_line_one_shot"]["mouth_close"] = False
    reasons = budget_test_reasons(ev)
    assert any("gaze_screen_direction" in r for r in reasons)
    assert any("mouth_close" in r for r in reasons)


def test_failure_showcase_minimum():
    ev = good()
    ev["failure_showcase"] = ev["failure_showcase"][:1]
    assert any("failure_showcase" in r for r in budget_test_reasons(ev))


def test_empty_evidence_fail_closed():
    assert budget_test_reasons(None)
    assert budget_test_reasons({})
