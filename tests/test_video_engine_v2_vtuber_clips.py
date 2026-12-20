"""Tests for the approved 30fps AI-animated VTuber clip library (assets/vtuber_v3_clips/)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from video_engine_v2.vtuber_clip_library import (
    FPS,
    VTuberClipLibrary,
    is_studio_shot,
    probe_frames,
    studio_engine,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
LIB_DIR = REPO_ROOT / "assets" / "vtuber_v3_clips"
EXPECTED_IDS = [
    "intro_welcome",
    "roast_laugh",
    "shocked_react",
    "explain_think",
    "celebrate_cheer",
    "outro_wave",
]


def _probe(path: Path) -> dict:
    return json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]
    ))


# ------------------------------------------------------------------ manifest integrity
def test_manifest_lists_all_six_approved_clips_with_metadata():
    m = json.loads((LIB_DIR / "manifest.json").read_text(encoding="utf-8"))
    ids = [c["id"] for c in m["clips"]]
    assert ids == EXPECTED_IDS
    assert (LIB_DIR / m["anchor_image"]).is_file()
    assert m["defaults"]["fps"] == 30
    assert m["defaults"]["seating"] == "cat_left_dog_right"
    for c in m["clips"]:
        for key in ("file", "beat_tags", "speaker_emphasis", "duration", "frames", "width", "height", "fps", "loop"):
            assert key in c, f"{c['id']} missing {key}"
        assert c["id"] in c["beat_tags"]
        assert c["speaker_emphasis"] in ("cat", "dog", "duo")
        assert c["loop"]["extension_mode"] == "boomerang"
        assert (LIB_DIR / c["file"]).is_file()


def test_clips_are_1080p30_silent_and_github_friendly():
    total = 0
    for p in sorted(LIB_DIR.iterdir()):
        total += p.stat().st_size
    assert total < 40 * 1024 * 1024, f"library too large for plain git: {total} bytes"
    lib = VTuberClipLibrary.load(REPO_ROOT)
    assert lib.available()
    for clip in lib.clips.values():
        size = clip.path.stat().st_size
        assert size < 8 * 1024 * 1024, f"{clip.id} is {size} bytes"
        pr = _probe(clip.path)
        streams = pr["streams"]
        assert not any(s["codec_type"] == "audio" for s in streams), f"{clip.id} must be silent"
        v = next(s for s in streams if s["codec_type"] == "video")
        assert (v["width"], v["height"]) == (1920, 1080)
        assert v["r_frame_rate"] == "30/1"
        assert v["pix_fmt"] == "yuv420p"
        assert v["codec_name"] == "h264"
        assert int(v["nb_frames"]) == clip.frames
        assert 5.0 <= clip.duration <= 6.5


def test_every_clip_starts_on_the_shared_anchor_plate():
    import numpy as np

    def gray(path: Path, first_only=True) -> "np.ndarray":
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1", "-vf", "scale=160:90,format=gray",
             "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).astype(float)

    anchor = gray(LIB_DIR / "anchor_duo_studio.png")
    lib = VTuberClipLibrary.load(REPO_ROOT)
    for clip in lib.clips.values():
        diff = np.abs(gray(clip.path) - anchor).mean()
        assert diff < 10.0, f"{clip.id} does not start on anchor plate (diff {diff:.1f})"


# ------------------------------------------------------------------ clip selection

def test_selection_maps_cues_speakers_and_emotions():
    lib = VTuberClipLibrary.load(REPO_ROOT)
    for cue in ("cat", "dog", "duo"):
        cid, _ = lib.select_clip(speaker=cue)
        assert cid in EXPECTED_IDS
    assert lib.select_clip(cue="intro")[0] == "intro_welcome"
    assert lib.select_clip(cue="roast")[0] == "roast_laugh"
    assert lib.select_clip(cue="shocked")[0] == "shocked_react"
    assert lib.select_clip(cue="explain")[0] == "explain_think"
    assert lib.select_clip(cue="celebrate")[0] == "celebrate_cheer"
    assert lib.select_clip(cue="outro")[0] == "outro_wave"
    for cid in EXPECTED_IDS:
        assert lib.select_clip(cue=cid)[0] == cid
    assert lib.select_clip(text="哈囉大家！歡迎回到幣圈報報")[0] == "intro_welcome"
    assert lib.select_clip(text="冷笑話時間：空軍烤肉派對")[0] == "roast_laugh"
    assert lib.select_clip(text="真的假的？太驚訝了")[0] == "shocked_react"
    assert lib.select_clip(text="我們來分析三個指標")[0] == "explain_think"
    assert lib.select_clip(text="BTC 衝破新高，大家歡呼")[0] == "celebrate_cheer"
    assert lib.select_clip(text="明天見，記得訂閱")[0] == "outro_wave"
    assert lib.select_clip(poses=["shocked_lean"])[0] == "shocked_react"
    assert lib.select_clip(poses=["excited_pump"])[0] == "celebrate_cheer"
    assert lib.select_clip(is_last_studio=True)[0] == "outro_wave"
    # explicit cue beats text
    assert lib.select_clip(cue="celebrate_cheer", text="歡迎")[0] == "celebrate_cheer"


def test_plan_segments_follow_beats_and_sum_to_shot_frames():
    lib = VTuberClipLibrary.load(REPO_ROOT)
    shot = {"id": "s1", "scene": "v2_studio_banter", "dur": 15.37, "start": 4.0, "params": {}}
    beats = [
        {"id": "b1", "shot": "s1", "speaker": "cat", "text": "歡迎回到節目", "start": 4.0},
        {"id": "b2", "shot": "s1", "speaker": "dog", "text": "真的假的太驚訝", "start": 9.0},
        {"id": "b3", "shot": "s1", "speaker": "cat", "text": "來看三個指標分析", "start": 14.0},
        {"id": "x", "shot": "other", "speaker": "cat", "text": "歡迎", "start": 0.0},
    ]
    plan = lib.plan_segments(shot, beats)
    assert [s.clip_id for s in plan] == ["intro_welcome", "shocked_react", "explain_think"]
    assert sum(s.frames for s in plan) == round(15.37 * FPS)
    assert plan[0].frames == round(5.0 * FPS)

    single = lib.plan_segments({"id": "s2", "dur": 3.0, "vtuber_clip": "outro_wave"}, [])
    assert len(single) == 1 and single[0].clip_id == "outro_wave" and single[0].frames == 90


# ------------------------------------------------------------------ duration matching
def test_boomerang_indices_are_continuous_and_exact():
    n = 181
    for target in (1, 45, 181, 182, 300, 360, 2 * n - 2, 2 * n, 1000):
        idx = VTuberClipLibrary.boomerang_indices(n, target)
        assert len(idx) == target
        assert all(0 <= i < n for i in idx)
        assert all(abs(b - a) <= 1 for a, b in zip(idx, idx[1:])), "boomerang jump detected"
    assert VTuberClipLibrary.boomerang_indices(n, 100) == list(range(100))



def test_render_shot_matches_exact_duration_trim_and_boomerang(tmp_path):
    lib = VTuberClipLibrary.load(REPO_ROOT)
    for dur in (2.5, 6.033, 13.2):  # trim, exact, boomerang extension
        out = tmp_path / f"shot_{dur}.mp4"
        shot = {"id": f"s{dur}", "scene": "v2_studio_banter", "dur": dur, "start": 0.0,
                "params": {"kicker": "冷笑話 // 測試", "headline": "少賣不等於搶買！"}}
        info = lib.render_shot(shot, [], out, tmp_path)
        expected = round(dur * FPS)
        assert info["frames"] == expected
        assert probe_frames(out) == expected
        v = next(s for s in _probe(out)["streams"] if s["codec_type"] == "video")
        assert (v["width"], v["height"], v["r_frame_rate"]) == (1920, 1080, "30/1")


def test_render_multi_beat_shot_concats_different_clips(tmp_path):
    lib = VTuberClipLibrary.load(REPO_ROOT)
    shot = {"id": "m", "scene": "v2_studio_banter", "dur": 20.0, "start": 10.0, "params": {}}
    beats = [
        {"id": "b1", "shot": "m", "speaker": "dog", "text": "歡迎回到節目", "start": 10.0},
        {"id": "b2", "shot": "m", "speaker": "cat", "text": "真的假的，太驚訝了吧", "start": 16.0},
        {"id": "b3", "shot": "m", "speaker": "dog", "text": "我們來分析這三個指標", "start": 23.0},
    ]
    out = tmp_path / "multi.mp4"
    info = lib.render_shot(shot, beats, out, tmp_path)
    assert len(info["segments"]) == 3
    assert probe_frames(out) == 600


def test_retired_gag_shot_becomes_studio_clip_with_stamp_overlay(tmp_path):
    lib = VTuberClipLibrary.load(REPO_ROOT)
    shot = {"id": "s02", "kind": "html", "scene": "v2_color_bars", "dur": 3.0, "start": 0.0,
            "params": {"stamp": "EXTREME FEAR 12"}}
    assert is_studio_shot(shot)
    out = tmp_path / "gag.mp4"
    lib.render_shot(shot, [], out, tmp_path)
    assert probe_frames(out) == 90
    assert (tmp_path / "vtuber_s02" / "kicker.txt").read_text(encoding="utf-8") == "EXTREME FEAR 12"


# ------------------------------------------------------------------ routing & banned gags
def test_studio_routing_defaults_to_clip_library(monkeypatch):
    # Channel rule: html default until clip ear placement is frame-verified;
    # clips are opt-in.
    monkeypatch.delenv("VTUBER_STUDIO_ENGINE", raising=False)
    assert studio_engine() == "html"
    monkeypatch.setenv("VTUBER_STUDIO_ENGINE", "clips")
    assert studio_engine() == "clips"
    assert is_studio_shot({"kind": "html", "scene": "v2_studio_banter"})
    assert is_studio_shot({"kind": "studio"})
    assert not is_studio_shot({"kind": "broll"})
    assert not is_studio_shot({"kind": "brand_intro"})
    assert not is_studio_shot({"kind": "html", "scene": "v2_kpi_slam"})
    assert not is_studio_shot({"kind": "channel_outro", "scene": "v2_outro_card"})
    src = (REPO_ROOT / "video_engine_v2" / "pipeline.py").read_text(encoding="utf-8")
    assert "vtuber_lib.render_shot(" in src
    assert "is_studio_shot(sh)" in src


def test_zero_tv_no_signal_or_smpte_color_bar_code():
    banned = [
        re.compile(r"color_bars", re.I),
        re.compile(r"smpte", re.I),
        re.compile(r"no[ _-]?signal", re.I),
        re.compile(r"signal interrupt", re.I),
        re.compile(r"test[ _-]?pattern", re.I),
    ]
    targets = list((REPO_ROOT / "video_engine_v2").rglob("*"))
    targets += [REPO_ROOT / "video_engine_v2" / "episodes" / "sample_daily_report.json"]
    checked = 0
    for p in targets:
        if not p.is_file() or p.suffix not in {".py", ".html", ".mjs", ".json"}:
            continue
        if p.name == "vtuber_clip_library.py":
            continue  # holds the retired-scene alias list used only to REPLACE such shots
        text = p.read_text(encoding="utf-8", errors="ignore")
        checked += 1
        for pat in banned:
            assert not pat.search(text), f"banned TV gag reference {pat.pattern!r} in {p.relative_to(REPO_ROOT)}"
    assert checked > 5
    html = (REPO_ROOT / "video_engine_v2" / "scenes_v2.html").read_text(encoding="utf-8")
    assert "render_v2_color_bars" not in html


def test_retired_gag_alias_is_routed_to_clips_not_rendered():
    assert is_studio_shot({"kind": "html", "scene": "v2_color_bars"})
    ep = json.loads((REPO_ROOT / "episodes" / "2026-12-20" / "episode_20261220.json").read_text(encoding="utf-8"))
    for sh in ep["shots"]:
        if sh.get("scene") == "v2_color_bars":
            assert is_studio_shot(sh)
