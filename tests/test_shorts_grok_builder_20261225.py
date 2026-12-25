"""Shorts GROK 原程式參數化 + fps30 閘門（Mo 2026-12-25 13:33-13:36）。

版型範本 v4Rr5apHPCE 100% 套用：幾何/配色/字級/動畫/fps 原值，
只換內容參數。任何版型參數改動 = 不合格，本測試逐值鎖定。
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from media.grok_template import (CONTINUOUS_ANIMATION, GROK_SHORTS,
                                 TEMPLATE_SOURCE)
from media.shorts_fps_gate import (evaluate, parse_frame_rate,
                                   static_ratio_from_diffs)
from media.shorts_layout import frame_layout_geometry

REPO = Path(__file__).resolve().parents[1]
BUILDER = REPO / "video_engine_v2" / "build_shorts_grok.py"
EPISODE = REPO / "video_engine_v2" / "episodes" / "shorts_grok_sol_ep02.json"


def test_template_source_and_fps_locked():
    assert TEMPLATE_SOURCE == "v4Rr5apHPCE"
    assert GROK_SHORTS["template_source"] == "v4Rr5apHPCE"
    assert GROK_SHORTS["canvas"] == (1080, 1920)
    assert GROK_SHORTS["fps"] == 30
    assert GROK_SHORTS["production_builder"] == \
        "video_engine_v2/build_shorts_grok.py"
    assert CONTINUOUS_ANIMATION["sample_fps"] == 30
    assert CONTINUOUS_ANIMATION["forbid_quantize_fps"] == 20
    assert CONTINUOUS_ANIMATION["static_frame_ratio_max"] == 0.25
    assert CONTINUOUS_ANIMATION["reference_static_ratio"] == 0.17


def test_banner_panel_stage_subtitle_exact_original_values():
    b = GROK_SHORTS["banner"]
    assert b["label_box"] == (48, 52, None, 118) and b["label_font"] == 38
    assert b["label_fill"] == (153, 69, 255, 240)  # 紫 pill，非深色
    assert b["channel_font"] == 34
    assert b["title_xy"] == (48, 142) and b["title_font"] == 54
    assert b["title_color"] == (20, 241, 149, 255)  # mint 單行，非白字兩行
    assert b["title_lines"] == 1 and b["title_max_w"] == 980
    assert GROK_SHORTS["panel"]["box"] == (48, 248, 1032, 825)
    assert GROK_SHORTS["panel"]["radius"] == 26
    assert GROK_SHORTS["stage_solo"] == (255, 846, 570, 560)
    assert GROK_SHORTS["stage_dual"] == (28, 846, 1024, 558)
    assert GROK_SHORTS["stage_radius"] == 24
    assert GROK_SHORTS["stage_outline_w"] == 6
    sub = GROK_SHORTS["subtitle"]
    assert sub["pill_left"] is True and sub["pill_font"] == 38
    assert sub["pill_h"] == 60 and sub["font"] == 48
    assert sub["bottom"] == 1534 and sub["center_x"] == 480
    assert GROK_SHORTS["bg"] == (8, 12, 24)
    assert GROK_SHORTS["grid_step"] == 72
    anim = GROK_SHORTS["anim"]
    assert anim["enter_s_range"] == (0.65, 0.85)
    assert anim["stagger_s"] == 0.35
    assert anim["countup_s_range"] == (1.4, 1.5)


def test_layout_geometry_matches_original():
    g = frame_layout_geometry("grok_panel_stage")
    assert g["title"] == (48, 142, 54)
    assert g["banner_label"] == (48, 52, 38)
    assert g["card_box"] == (48, 248, 1032, 825)
    assert g["host_solo"] == (255, 846, 570, 560)
    assert g["host_dual"] == (28, 846, 1024, 558)
    assert g["subtitle_bottom"] == 1534 and g["subtitle_center_x"] == 480
    assert g["fps"] == 30 and g["template_source"] == "v4Rr5apHPCE"


def test_builder_is_parameterized_original_logic():
    src = BUILDER.read_text(encoding="utf-8")
    # 原程式常數/邏輯原封不動
    assert "W, H, FPS, SR = 1080, 1920, 30, 48000" in src
    assert 'TEMPLATE_SOURCE = "v4Rr5apHPCE"' in src
    assert "t = i / FPS" in src  # 每幀 t*30 連續取樣
    assert "pingpong_index(i, len(frames))" in src
    assert "ease_out_quart(min(1.0, t / 0.85))" in src
    assert "(t - i * 0.35) / 0.65" in src
    assert "return \"dual\", (28, 846, 1024, 558)" in src
    assert "return \"solo\", (255, 846, 570, 560)" in src
    assert "y2 = SAFE_BOTTOM - 6" in src
    # 禁止 20fps 量化/取幀回歸
    for banned in ("* 20) / 20", "round(p * 20", "int(t * 20",
                   "progress = round", "FPS = 20"):
        assert banned not in src, banned
    # 內容參數化入口存在
    assert "def load_episode" in src and "def validate_episode" in src
    assert "--episode" in src


def test_episode_example_is_original_content_and_validates():
    from video_engine_v2.build_shorts_grok import load_episode
    ep = load_episode(EPISODE)
    assert ep["banner_label"] == "加密貨幣深入介紹 EP02"
    assert ep["title"] == "Solana (SOL) 跌 80%，華爾街為何還在買？"
    assert len(ep["beats"]) == 9
    assert ep["beats"][0]["panel"]["price_from"] == 295.4


def test_episode_rejects_layout_changes():
    from video_engine_v2.build_shorts_grok import validate_episode
    ep = json.loads(EPISODE.read_text(encoding="utf-8"))
    for mutate in (
            lambda e: e.update(fps=20),
            lambda e: e["beats"][0].update(color=[0, 0, 0]),
            lambda e: e["beats"][0]["panel"].update(font_size=20),
            lambda e: e["beats"][0].update(visual="new_layout")):
        bad = json.loads(json.dumps(ep))
        mutate(bad)
        with pytest.raises(ValueError):
            validate_episode(bad)


def test_fps_gate_logic_original_passes_noon_example_blocked():
    assert parse_frame_rate("30/1") == 30
    assert parse_frame_rate("30000/1001") == pytest.approx(29.97, abs=0.01)
    # 原片 17% 靜止 -> 通過；中午版 33% -> 擋；20fps -> 擋
    diffs_17 = [0.0] * 17 + [5.0] * 83
    diffs_33 = [0.0] * 33 + [5.0] * 67
    assert static_ratio_from_diffs(diffs_17)[0] == pytest.approx(0.17)
    assert evaluate(30, diffs_17)["ok"] is True
    blocked = evaluate(30, diffs_33)
    assert blocked["ok"] is False and blocked["static_frame_ratio"] == 0.33
    assert evaluate(20, diffs_17)["ok"] is False
    assert evaluate(30, [])["ok"] is False


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
                    reason="ffmpeg/ffprobe required")
def test_fps_gate_synthetic_videos(tmp_path):
    from media.shorts_fps_gate import check_shorts_fps
    moving = tmp_path / "moving30.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", "testsrc2=size=270x480:rate=30:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(moving)],
        check=True)
    result = check_shorts_fps(moving)
    assert result["fps"] == 30 and result["fps_ok"] is True
    assert result["ok"] is True, result

    static = tmp_path / "static30.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", "color=c=0x080c18:size=270x480:rate=30:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(static)],
        check=True)
    result = check_shorts_fps(static)
    assert result["fps"] == 30 and result["ok"] is False
    assert result["static_frame_ratio"] > 0.25
