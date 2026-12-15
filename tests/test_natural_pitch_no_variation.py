"""Mo 2026-12-15：旁白不改變音調——SSML 不得含 pitch/rate 情緒調整。"""
import re

from scripts.voice_text import _EMOTION, build_ssml_inner, plan_dialogue_pitches


def test_emotion_table_neutral():
    for style in _EMOTION.values():
        assert style["rate"] == "100%"
        assert style["pitch"] == "+0.0st"


def test_ssml_has_no_pitch_rate_or_emphasis():
    samples = [
        "[excited]比特幣大漲突破新高！",
        "[serious]風險很高，真的嗎？",
        "[data]比特幣45,721美元，跌4.2%。",
        "為什麼會這樣呢？關鍵在於槓桿。但是不要追高。",
    ]
    for text in samples:
        ssml = build_ssml_inner(text)
        assert "pitch=" not in ssml, ssml
        assert "rate=" not in ssml, ssml
        assert "<emphasis" not in ssml, ssml
        assert "<prosody" not in ssml, ssml


def test_plan_pitches_all_zero():
    plan = plan_dialogue_pitches([("女", "[excited]大漲！"), ("男", "[serious]小心風險。")])
    for prev, prev2 in plan:
        assert prev in (None, 0.0)
        assert prev2 in (None, 0.0)


def test_google_role_pitch_zero():
    from media.tts import _resolve_voice_settings
    assert _resolve_voice_settings("女")["pitch"] == 0.0
    assert _resolve_voice_settings("男")["pitch"] == 0.0
