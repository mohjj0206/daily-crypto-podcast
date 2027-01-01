"""案例敘事閘門測試（Hub §20，學 pYCCmzcsFVo 技巧 49-55）。"""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from narrative_case_gate import (  # noqa: E402
    TECHNIQUES, assert_narrative_case, narrative_case_reasons)


def good(line="bitdog"):
    ev = {
        "line": line,
        "cold_open": {
            "then": "以前提貨區塞滿排隊結帳的人",
            "now": "如今同一間店整排人坐沙發吹冷氣滑手機",
            "stakes": "七家大店停運、八棟賣場求售",
            "central_question": "從哪一天開始大家只逛不買？",
            "question_at_sec": 29,
            "host_intro_after_question": True,
        },
        "characters": [{
            "name": "張春草（化名）",
            "source": "採訪報導（化名標示）",
            "appearances": [
                {"at_sec": 49, "stage": "1998 七歲逛徐匯店"},
                {"at_sec": 150, "stage": "2016 獨居改造租屋"},
                {"at_sec": 640, "stage": "如今試坐不到沙發"},
            ],
        }],
        "priced_walkthrough": {
            "item": "BILLY 書櫃", "sticker": 399,
            "addons": [{"label": "標準貨車配送", "amount": 89}],
            "total": 488, "addon_pct_of_sticker": 22.3,
        },
        "counterweights": [
            {"claim": "運費讓公式失靈",
             "boundary": "買小件或整車攤提其實還是划算"},
            {"claim": "中國市場崩壞",
             "boundary": "全球仍淨賺，中國虧不代表全球虧"},
        ],
        "comment_question": {
            "text": "你進宜家是買傢俱，還是吃肉丸吹冷氣？",
            "options": ["買傢俱", "吃肉丸吹冷氣"],
            "first_at_sec": 35, "repeated_at_end": True,
        },
        "closing_test": {
            "action": "拍下想買的傢俱，回家門口看十秒再決定",
            "seconds": 10,
            "thesis_link": "驗證你買的是東西還是店家擺好的樣子",
        },
        "thumbnail": {"real_scene_photo": True,
                      "subject_outline": True, "text": "IKEA神話崩壞"},
    }
    return ev


def test_techniques_registered_49_to_60():
    assert [t["id"] for t in TECHNIQUES] == [49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60]


def test_good_bitdog_passes():
    assert narrative_case_reasons(good(), line="bitdog") == []
    assert_narrative_case(good(), line="bitdog")


def test_missing_evidence_fails_closed():
    assert narrative_case_reasons(None)
    assert narrative_case_reasons({})


def test_cold_open_late_question_and_host_first_blocked():
    ev = good(); ev["cold_open"]["question_at_sec"] = 120
    assert any("太晚" in r for r in narrative_case_reasons(ev, "bitdog"))
    ev = good(); ev["cold_open"]["host_intro_after_question"] = False
    assert any("主持介紹" in r for r in narrative_case_reasons(ev, "bitdog"))
    ev = good(); ev["cold_open"]["central_question"] = "今天聊宜家"
    assert any("核心問句" in r for r in narrative_case_reasons(ev, "bitdog"))


def test_character_thread_needs_three_staged_appearances_and_source():
    ev = good(); ev["characters"][0]["appearances"] = \
        ev["characters"][0]["appearances"][:2]
    assert any("貫穿人物" in r for r in narrative_case_reasons(ev, "bitdog"))
    ev = good(); ev["characters"][0]["source"] = ""
    assert any("缺來源" in r for r in narrative_case_reasons(ev, "bitdog"))


def test_weekly_character_exemption_must_be_written():
    ev = good("weekly"); ev["characters"] = []; del ev["thumbnail"]
    assert any("豁免須寫理由" in r for r in narrative_case_reasons(ev, "weekly"))
    ev["character_exemption"] = "數據線以六燈為主體，無人物線"
    assert narrative_case_reasons(ev, "weekly") == []


def test_priced_walkthrough_arithmetic_verified():
    ev = good(); ev["priced_walkthrough"]["total"] = 500
    assert any("算術錯誤" in r for r in narrative_case_reasons(ev, "bitdog"))
    ev = good(); ev["priced_walkthrough"]["addon_pct_of_sticker"] = 10
    assert any("占比錯誤" in r for r in narrative_case_reasons(ev, "bitdog"))


def test_counterweights_and_comment_and_closing_test():
    ev = good(); ev["counterweights"] = ev["counterweights"][:1]
    assert any("邊界句不足" in r for r in narrative_case_reasons(ev, "bitdog"))
    ev = good(); ev["comment_question"]["options"] = ["買", "逛", "吃"]
    assert any("二選一" in r for r in narrative_case_reasons(ev, "bitdog"))
    ev = good(); ev["comment_question"]["repeated_at_end"] = False
    assert any("重問" in r for r in narrative_case_reasons(ev, "bitdog"))
    ev = good(); ev["closing_test"]["seconds"] = 600
    assert any("60秒" in r for r in narrative_case_reasons(ev, "bitdog"))


def test_shorts_compressed_rules_and_funnel_exemption():
    ev = good("shorts")
    ev["characters"] = []
    ev["character_exemption"] = "Shorts 無人物線"
    ev["cold_open"]["question_at_sec"] = 10
    ev["counterweights"] = ev["counterweights"][:1]
    del ev["comment_question"]; del ev["thumbnail"]
    ev["comment_exemption"] = "引流型 CTA 導主片優先"
    assert narrative_case_reasons(ev, "shorts") == []
    ev2 = copy.deepcopy(ev); ev2["cold_open"]["question_at_sec"] = 40
    assert any("太晚" in r for r in narrative_case_reasons(ev2, "shorts"))


def test_thumbnail_technique_only_bitdog_celebrity():
    ev = good("anti_scam")
    assert any("不得覆蓋" in r for r in narrative_case_reasons(ev, "anti_scam"))
    ev = good(); ev["thumbnail"]["text"] = "這串縮圖文字實在太長了超過八個字"
    assert any("<=8字" in r for r in narrative_case_reasons(ev, "bitdog"))


def test_myth_collapse_evidence_validated_when_present():
    ev = good()
    ev["myth_collapse"] = {
        "myth_claim": "鑽石保值恆久遠",
        "reversal_stakes": "實驗室鑽批發跌90%",
        "mechanism": {"origin": "1947廣告標語", "maintenance": "供給管理",
                      "collapse": "實驗室複製供給"},
        "named_persons": [
            {"name": "法蘭西絲", "source": "廣告史紀錄", "numbers": "1947年寫標語"},
            {"name": "回收測試戒指", "source": "公開測試", "numbers": "4500變1850美元"}],
        "verdict_question": "急著換現金，誰會掏錢買？",
    }
    assert narrative_case_reasons(ev, "bitdog") == []
    ev["myth_collapse"]["mechanism"]["collapse"] = ""
    assert any("機制三段" in r for r in narrative_case_reasons(ev, "bitdog"))
    ev = good(); ev["myth_collapse"] = {"myth_claim": "x"}
    assert len(narrative_case_reasons(ev, "bitdog")) >= 3
