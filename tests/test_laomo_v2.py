import pytest
from video_engine_v2 import laomo_v2 as v2


def _sample_spec():
    return {
        "outfit": "grey",
        "pitch": 0.68,
        "lines": [
            {"text": "我是老莫，先看總覽。", "card": 0, "pause_after": 0.35},
            {"text": "接著切換到第二張卡片，這句夠長可以自動觸發滑手機切換動作並輪替自然手勢。", "card": 1, "pause_after": 0.90},
            {"text": "第三段繼續說明鏈上估值指標與籌碼結構變化。", "card": 1, "gesture": "count_fingers"},
            {"text": "我是老莫，我們下次見。", "card": 1, "gesture": "point_screen"},
        ],
        "screen_cards": [
            {"eyebrow": "01 / 總覽", "title": "測試總覽", "kind": "rings", "lines": [["項目A", "green"]]},
            {"eyebrow": "02 / 細節", "title": "測試細節", "kind": "bars", "lines": [["項目B", "red"]]},
        ],
    }


def test_normalize_spec_rules():
    plan = v2.normalize_spec(_sample_spec())
    assert plan["outfit"] == "grey"
    assert plan["pitch"] == 0.68
    # Pause capped at MAX_PAUSE (0.60s)
    assert plan["lines"][1]["pause_after"] == v2.MAX_PAUSE
    # Final line MUST force settle looking at camera regardless of input gesture
    assert plan["lines"][-1]["is_last"] is True
    assert plan["lines"][-1]["gesture"] == "settle"


def test_same_outfit_assert():
    for g in v2.GESTURES_V2:
        clip = v2.gesture_clip(g, "grey")
        assert clip[3] == "grey"
    with pytest.raises(ValueError):
        v2.normalize_spec({**_sample_spec(), "outfit": "red_suit"})


def test_gesture_schedule_tap_phone_and_farewell():
    plan = v2.normalize_spec(_sample_spec())
    tl = []
    t = 0.0
    for ln in plan["lines"]:
        dur = 6.0
        tl.append({**ln, "start": t, "end": t + dur, "duration": dur, "subtitles": []})
        t += dur + ln["pause_after"]
    segs = v2.gesture_schedule(tl, outfit="grey")
    assert len(segs) >= 4
    # All segments strictly match grey outfit
    assert all(s["outfit"] == "grey" for s in segs)
    # Card transition triggers automatic tap_phone
    assert any(s["gesture"] == "tap_phone" for s in segs)
    # Final segment is strictly settle
    assert segs[-1]["gesture"] == "settle"
    assert segs[-1]["clip"] == "settle-camera-grey"


def test_voice_chain_and_subtitles():
    chain = v2.voice_chain(0.68)
    assert "rubberband=pitch=0.68:formant=shifted" in chain
    assert "pan=stereo|c0=c0|c1=c0" in chain
    chunks = v2.subtitle_chunks("這是一段很長很長的老莫分析台詞，用來驗證自動切分後每一行都不會超過上限字數。")
    assert len(chunks) >= 2
    assert all(len(c) <= v2.SUBTITLE_MAX_CHARS for c in chunks)


def test_no_person_crossfade_and_hard_cut_rules():
    from pathlib import Path
    src = Path(v2.__file__).read_text(encoding="utf-8")
    assert v2.CROSSFADE_SECONDS == 0.0
    assert "prev_small" not in src
    assert v2.TRANSITION_MODE == "hard_cut"


def test_forward_only_playback_no_reverse():
    from pathlib import Path
    src = Path(v2.__file__).read_text(encoding="utf-8")
    assert "pingpong" not in src
    assert not hasattr(v2, "pingpong_position")
    span = 4.5
    vals = [v2.forward_position(i / 30.0, span) for i in range(0, 400)]
    assert all(b >= a - 1e-9 for a, b in zip(vals, vals[1:]))  # 單調不減＝永不倒轉
    assert max(vals) <= span + 1e-9


def _long_timeline(durs):
    plan = v2.normalize_spec(_sample_spec())
    tl, t = [], 0.0
    for ln, d in zip(plan["lines"], durs):
        subs = [{"text": "x", "start": t + d * k / 4.0, "end": t + d * (k + 1) / 4.0} for k in range(4)]
        tl.append({**ln, "start": t, "end": t + d, "duration": d, "subtitles": subs})
        t += d + ln["pause_after"]
    return tl


def test_long_lines_hard_cut_to_complementary_forward_clips():
    tl = _long_timeline([14.0, 12.0, 11.0, 7.0])
    segs = v2.assign_punch_framing(v2.gesture_schedule(tl, outfit="grey"))
    for a, b in zip(segs, segs[1:]):
        assert abs(a["end"] - b["start"]) < 1e-6
    # 每段不得超過其片段正向可用長度
    for s in segs:
        cap = (s["clip_end"] - s["clip_start"])
        assert s["end"] - s["start"] <= cap + 1e-6, s
    # 長句必定被切成多段，且相鄰段使用不同片段與不同手勢
    assert len(segs) > len(tl)
    for a, b in zip(segs, segs[1:]):
        if a["line_index"] == b["line_index"] and a["gesture"] != "tap_phone":
            assert a["clip"] != b["clip"] or a["gesture"] == "settle"
    # 互補切點落在子句邊界
    bounds = {round(sp["start"], 6) for ln in tl for sp in ln["subtitles"]}
    line_starts = {round(ln["start"], 6) for ln in tl}
    for prev, s in zip(segs, segs[1:]):
        st = round(s["start"], 6)
        if st in line_starts or prev["gesture"] == "tap_phone":
            continue
        assert st in bounds, s
    assert [s["framing"] for s in segs[:2]] == ["normal", "punch_in"]
    assert segs[-1]["gesture"] == "settle"


def test_segments_contiguous_alternate_framing_and_line_boundaries():
    plan = v2.normalize_spec(_sample_spec())
    tl, t = [], 0.0
    for ln in plan["lines"]:
        tl.append({**ln, "start": t, "end": t + 6.0, "duration": 6.0, "subtitles": []})
        t += 6.0 + ln["pause_after"]
    segs = v2.assign_punch_framing(v2.gesture_schedule(tl, outfit="grey"))
    for a, b in zip(segs, segs[1:]):
        assert abs(a["end"] - b["start"]) < 1e-6
    assert [s["framing"] for s in segs[:3]] == ["normal", "punch_in", "normal"]
    for s in segs:
        assert s["end"] - s["start"] <= (s["clip_end"] - s["clip_start"]) + 1e-6
