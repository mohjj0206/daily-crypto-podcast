"""動畫順暢定版（Mo 2026-12-24）：30fps、揭示以秒計、全幕微推。"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from media.shorts_info_card import REVEAL_SEC, SHORTS_FPS, reveal_progress


def test_shorts_fps_is_30():
    assert SHORTS_FPS == 30


def test_reveal_finishes_in_seconds_not_scene_fraction():
    assert reveal_progress(1.2 / 12, scene_dur_sec=12) == 1.0
    assert reveal_progress(0.6 / 12, scene_dur_sec=12) == 0.5
    assert REVEAL_SEC <= 1.5


def test_reveal_legacy_progress_capped():
    assert reveal_progress(0.2) == 1.0
    assert reveal_progress(0.0) == 0.0


def test_compose_whole_scene_push_and_overlay_fade():
    src = (pathlib.Path(__file__).resolve().parents[1]
           / "media/scene_engine/compose.py").read_text(encoding="utf-8")
    assert "_span = max(24" in src
    assert "fade=t=in" in src and "eval=frame" in src
