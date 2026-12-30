import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.quality_gate import MIN_SCORE, quality_gate_reasons

FULL = {k: True for k in ("fact","claim_picture","subtitle","audio_stereo",
        "voice","speech_rate","thumbnail","joke_cta","material","no_internal_terms","audience_fit","memory_point")}

def test_threshold_is_90_for_all():
    assert MIN_SCORE == 90
    assert quality_gate_reasons({"self_score": 89, "checks": FULL})
    assert quality_gate_reasons({"self_score": 85, "checks": FULL})
    assert quality_gate_reasons({"self_score": 88, "checks": FULL})
    assert quality_gate_reasons({"self_score": 90, "checks": FULL}) == []
    assert quality_gate_reasons({"self_score": 95, "checks": FULL}) == []

def test_missing_evidence_or_checks_blocked():
    assert quality_gate_reasons(None)
    assert quality_gate_reasons({"self_score": 95})
    bad = dict(FULL); bad["audio_stereo"] = False
    assert quality_gate_reasons({"self_score": 95, "checks": bad})

def test_audience_and_memory_point_required():
    for k in ("audience_fit", "memory_point"):
        bad = dict(FULL); del bad[k]
        assert quality_gate_reasons({"self_score": 95, "checks": bad})
