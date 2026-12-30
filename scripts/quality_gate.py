"""全線品質門檻閘門（Mo 2026-12-30 定版，取代 85/88）。

所有影片（含 Shorts）自評 >=90 才可過關上線，無例外分級。
公開路徑（翻公開、公開上傳）須附品質證據 JSON：
{"self_score": 90, "line": "daily|shorts|anti_scam|...",
 "checks": {"fact": true, "claim_picture": true, "subtitle": true,
            "audio_stereo": true, "voice": true, "speech_rate": true,
            "thumbnail": true, "joke_cta": true, "material": true,
            "no_internal_terms": true, "audience_fit": true,
            "memory_point": true}}
缺證據、缺檢查項、分數 <90 一律 fail-closed 擋公開。
audience_fit＝對照主要觀眾（台灣剛入幣圈、怕被騙、長期持有）選題講法；
memory_point＝每片一個記憶點（判別句/鬥嘴梗/關鍵數字擇一突出）。
"""
MIN_SCORE = 90
REQUIRED_CHECKS = (
    "fact", "claim_picture", "subtitle", "audio_stereo", "voice",
    "speech_rate", "thumbnail", "joke_cta", "material",
    "no_internal_terms", "audience_fit", "memory_point",
)

def quality_gate_reasons(evidence):
    if not isinstance(evidence, dict):
        return ["缺品質證據（self_score>=90＋逐項檢查）"]
    reasons = []
    try:
        score = float(evidence.get("self_score"))
    except (TypeError, ValueError):
        return ["品質證據缺 self_score"]
    if score < MIN_SCORE:
        reasons.append(f"自評 {score:g} 未達 {MIN_SCORE} 分門檻，不得公開")
    checks = evidence.get("checks") or {}
    missing = [k for k in REQUIRED_CHECKS if checks.get(k) is not True]
    if missing:
        reasons.append("品質檢查未全過：" + ",".join(missing))
    return reasons

def assert_quality(evidence):
    reasons = quality_gate_reasons(evidence)
    if reasons:
        raise RuntimeError("[Quality Gate] " + "；".join(reasons))
