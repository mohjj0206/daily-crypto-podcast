"""標題位置輪替（2026-12-26 日報 run 51847247530 版型多樣性閘門根因）。

圖卡全刪後（Mo 2026-12-25）日報只剩素材全幅＋字幕＋標題，
標題預設永遠左上使版型只剩 photo_tl/video_tl、相鄰重複率
0.61 被閘門擋下。無安全約束幕標題左右輪替；有 text_safe_side
或 subject_box 的幕維持安全側，絕不為輪替壓主體。
"""
from media.scene_engine.compose import (
    choose_text_side, plan_preferred_text_sides)


def _scene(kind="video", **kw):
    scene = {"scene_type": kind, "asset": {}}
    scene.update(kw)
    return scene


def test_unconstrained_scenes_alternate_title_side():
    scenes = [_scene("video"), _scene("video"), _scene("photo"),
              _scene("video")]
    sides = plan_preferred_text_sides(scenes)
    assert sides == ["tl", "tr", "tl", "tr"]
    assert [s["preferred_text_side"] for s in scenes] == sides


def test_safe_side_and_subject_box_are_never_overridden():
    scenes = [
        _scene("video"),
        _scene("video", asset={"text_safe_side": "left"}),
        _scene("photo", asset={"subject_box": [0.6, 0.1, 0.9, 0.5]}),
        _scene("video"),
    ]
    sides = plan_preferred_text_sides(scenes)
    # 安全幕維持 tl（標記 left／主體在右），下一幕與前幕相反輪替到 tr
    assert sides == ["tl", "tl", "tl", "tr"]
    assert "preferred_text_side" not in scenes[1]
    assert "preferred_text_side" not in scenes[2]


def test_preferred_never_beats_safety_in_choose_text_side():
    assert choose_text_side(None, "left", "tr") == "tl"
    assert choose_text_side([0.1, 0.1, 0.4, 0.5], None, "tl") == "tr"
    assert choose_text_side(None, None, "tr") == "tr"
    assert choose_text_side(None, None, None) == "tl"


def test_layout_adjacent_repeat_ratio_drops_below_gate():
    # 41 幕全 video、無約束：輪替後相鄰版型永不重複（閘門門檻 0.60）
    scenes = [_scene("video") for _ in range(41)]
    sides = plan_preferred_text_sides(scenes)
    layouts = [f"video_{side}" for side in sides]
    repeats = sum(1 for a, b in zip(layouts, layouts[1:]) if a == b)
    assert repeats / (len(layouts) - 1) < 0.60
    assert len(set(layouts)) >= 2
