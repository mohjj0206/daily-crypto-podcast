"""Mo 2026-12-24 21:11-21:13 主播片段規則測試。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from media.host_clip_rules import (  # noqa: E402
    classify_action, host_clip_reasons, is_quarantined,
    rects_overlap, select_host_clip,
)

SPEAK = {"clip_id": "meow_speak_01", "action": "speaking"}
SPEAK2 = {"clip_id": "meow_speak_02", "action": "speaking"}
LISTEN = {"clip_id": "meow_listen_01", "action": "listening_touch_headphone"}
FLICKER = {"clip_id": "meow_bad_01", "action": "speaking",
           "defects": ["ear_flicker"]}


def test_quarantine_ear_flicker_excluded():
    assert is_quarantined(FLICKER)
    assert is_quarantined({"clip_id": "x", "defects": ["頭緣不穩"]})
    assert not is_quarantined(SPEAK)
    assert select_host_clip([FLICKER, SPEAK]) is SPEAK


def test_listening_not_for_narration():
    assert classify_action(LISTEN) == "listening"
    assert select_host_clip([LISTEN, SPEAK], has_narration=True) is SPEAK
    # 停頓／轉場無旁白段才可 listening
    assert select_host_clip([LISTEN], has_narration=False) is LISTEN
    # 未分類不得配旁白（fail-closed）
    assert select_host_clip([{"clip_id": "u"}], has_narration=True) is None


def test_scene_reasons_action_mismatch():
    scenes = [{"narration_text": "比特幣上漲", "host_clip": LISTEN}]
    reasons = host_clip_reasons(scenes)
    assert any(r.startswith("host_clip_action_mismatch") for r in reasons)
    ok = [{"narration_text": "比特幣上漲", "host_clip": SPEAK},
          {"narration_text": "", "host_clip": LISTEN}]
    assert host_clip_reasons(ok) == []


def test_duplicate_clip_even_with_offset():
    scenes = [
        {"narration_text": "a", "host_clip": dict(SPEAK, offset=0)},
        {"narration_text": "b", "host_clip": dict(SPEAK, offset=2.5)},
    ]
    reasons = host_clip_reasons(scenes)
    assert any(r.startswith("host_clip_duplicate_in_video") for r in reasons)
    assert select_host_clip([SPEAK, SPEAK2],
                            used_clip_ids=["meow_speak_01"]) is SPEAK2


def test_quarantined_scene_blocked():
    scenes = [{"narration_text": "a", "host_clip": FLICKER}]
    assert any(r.startswith("host_clip_quarantined")
               for r in host_clip_reasons(scenes))


def test_info_card_source_not_covered_by_legend():
    assert rects_overlap([10, 700, 200, 24], [10, 710, 400, 30])
    assert not rects_overlap([10, 700, 200, 24], [10, 740, 400, 30])
    scene = {"info_card_layout": {"source_rect": [10, 700, 200, 24],
                                  "legend_rect": [10, 710, 400, 30]}}
    assert any(r.startswith("info_card_source_covered_by_legend")
               for r in host_clip_reasons([scene]))
