import os, sys, copy
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.anti_scam_rules import THUMBNAIL_SPEC, validate_thumbnail
from scripts.quality_gate import quality_gate_reasons

FULL = {k: True for k in ("fact","claim_picture","subtitle","audio_stereo","voice",
    "speech_rate","thumbnail","joke_cta","material","no_internal_terms",
    "audience_fit","memory_point","opening_no_preamble","red_box_alignment",
    "thumbnail_bottom_bar")}

def good_thumb():
    t = copy.deepcopy(THUMBNAIL_SPEC)
    t["headline"]["text_lines"] = ["假冒Apple", "沒買收9萬元"]
    t["bottom_bar"]["content_line"] = "先查Apple購買紀錄"
    return t

def test_bottom_bar_ok_and_script_consistent():
    assert validate_thumbnail(good_thumb(), ["Apple"],
        script_text="先查Apple購買紀錄，真有扣款才打銀行") == []

def test_missing_bottom_bar_blocked():
    t = good_thumb(); del t["bottom_bar"]
    assert validate_thumbnail(t, ["Apple"], script_text="先查Apple購買紀錄")

def test_wrong_content_line_blocked():
    # Mo 2026-12-31 教訓：劇本查Apple購買紀錄，縮圖寫查銀行
    t = good_thumb(); t["bottom_bar"]["content_line"] = "自己查銀行"
    errs = validate_thumbnail(t, ["Apple"], script_text="先查Apple購買紀錄")
    assert any("不一致" in e for e in errs)

def test_quality_gate_anti_scam_requires_bottom_bar():
    ev = {"self_score": 95, "line": "anti_scam", "checks": dict(FULL)}
    assert quality_gate_reasons(ev) == []
    del ev["checks"]["thumbnail_bottom_bar"]
    assert quality_gate_reasons(ev)
