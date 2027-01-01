import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.quality_gate import MIN_SCORE, quality_gate_reasons

FULL = {k: True for k in ("fact","claim_picture","subtitle","audio_stereo",
        "voice","speech_rate","thumbnail","joke_cta","material","no_internal_terms","audience_fit","memory_point","opening_no_preamble","script_fluency","monetization_authenticity",
        "storytelling_presentation","narrative_case")}

def test_threshold_is_95_for_all():
    # Mo 2026-12-31 23:25：品質門檻改 95 分，90 不再過關
    assert MIN_SCORE == 95
    assert quality_gate_reasons({"self_score": 89, "checks": FULL})
    assert quality_gate_reasons({"self_score": 90, "checks": FULL})
    assert quality_gate_reasons({"self_score": 94, "checks": FULL})
    assert quality_gate_reasons({"self_score": 95, "checks": FULL}) == []
    assert quality_gate_reasons({"self_score": 100, "checks": FULL}) == []

def test_missing_evidence_or_checks_blocked():
    assert quality_gate_reasons(None)
    assert quality_gate_reasons({"self_score": 95})
    bad = dict(FULL); bad["audio_stereo"] = False
    assert quality_gate_reasons({"self_score": 95, "checks": bad})

def test_audience_and_memory_point_required():
    for k in ("audience_fit", "memory_point"):
        bad = dict(FULL); del bad[k]
        assert quality_gate_reasons({"self_score": 95, "checks": bad})

def test_red_box_misaligned_deducts_50_caps_at_50():
    # Mo 2026-12-30 定版：紅框歪一處直接扣50分（最高50分，永遠不到95擋交付）
    from scripts.quality_gate import apply_red_box_penalty
    assert apply_red_box_penalty(100, 1) == 50
    assert apply_red_box_penalty(95, 2) == 45
    assert apply_red_box_penalty(90, 1) == 40
    assert apply_red_box_penalty(95, 0) == 95  # 對準不扣此項，其他照評
    ev = {"self_score": 100, "line": "anti_scam", "red_box_misaligned": 1,
          "checks": dict(FULL, red_box_alignment=False)}
    assert quality_gate_reasons(ev)  # 滿分宣稱也擋下
    ev2 = {"self_score": 95, "line": "anti_scam", "red_box_misaligned": 0,
           "checks": dict(FULL, red_box_alignment=True, thumbnail_bottom_bar=True, dual_host_qa=True)}
    assert quality_gate_reasons(ev2) == []
    ev3 = {"self_score": 95, "line": "anti_scam", "checks": FULL}
    assert quality_gate_reasons(ev3)  # 防詐缺紅框檢查項 fail-closed
