"""Unit tests for formalized video_engine_v2 (lip-sync hysteresis, crosstalk jokes, asset library, subtitles)."""

from __future__ import annotations

import numpy as np

from video_engine_v2.asset_library import AssetLibrary
from video_engine_v2.crosstalk_jokes import CrosstalkJokeEngine
from video_engine_v2.lipsync import compute_smoothed_mouth_states
from video_engine_v2.subtitles import style_subtitle_text


def test_lipsync_enforces_natural_hold_hysteresis():
    """Verify mouth states do not jitter frame-by-frame (minimum hold >= 3-4 frames)."""
    sr = 48000
    fps = 30
    dur = 3.0
    n_samples = int(sr * dur)
    t = np.linspace(0, dur, n_samples, endpoint=False, dtype=np.float32)
    # Rapidly modulated speech-like signal (12 Hz syllable envelope)
    env = (0.5 + 0.5 * np.sin(2 * np.pi * 12.0 * t)) * (t > 0.3) * (t < 2.6)
    buf = (np.sin(2 * np.pi * 220 * t) * env * 0.4).astype(np.float32)

    states, rms = compute_smoothed_mouth_states(buf, int(dur * fps), sample_rate=sr, fps=fps, min_hold_frames=4)
    assert len(states) == int(dur * fps)
    assert len(rms) == int(dur * fps)
    assert max(states) >= 2

    # Measure run lengths of active (non-zero) mouth states
    runs = []
    cur = states[0]
    run_len = 1
    for s in states[1:]:
        if s == cur:
            run_len += 1
        else:
            if cur > 0:
                runs.append(run_len)
            cur = s
            run_len = 1
    if cur > 0:
        runs.append(run_len)

    assert runs, "Expected active speech runs"
    assert min(runs) >= 3, f"Detected jittery mouth run shorter than 3 frames: {runs}"


def test_crosstalk_engine_selects_and_avoids_repeats():
    eng = CrosstalkJokeEngine()
    p1 = eng.select_for_regime("extreme_fear")
    p2 = eng.select_for_regime("extreme_fear")
    assert p1 is not None and p2 is not None
    assert p1["id"] != p2["id"]
    assert eng.get_catchphrase("以太喵", "opening_reactions")


def test_asset_library_resolves_reusable_assets():
    lib = AssetLibrary()
    assert lib.vtuber_sprite_dir.exists()
    sprites = list(lib.vtuber_sprite_dir.glob("*.png"))
    assert len(sprites) == 16
    clip = lib.find_broll_by_tags(["wallstreet", "etf"])
    assert clip.exists()
    assert lib.get_broll_by_id("metaphor_bull_vs_bear").exists()


def test_subtitle_semantic_color_tags():
    styled = style_subtitle_text("BTC 衝破 <g>$47,067</g>，空單爆倉 <r>$3.13 億</r>")
    assert r"\c&H78F04B&" in styled
    assert r"\c&H5252FF&" in styled


def test_shorts_window_selection_skips_intro():
    from video_engine_v2.shorts_builder import select_best_shorts_window
    tl = {
        "total_dur": 120.0,
        "shots": [
            {"id": "s01", "kind": "broll", "start": 0.0, "end": 5.0},
            {"id": "s04", "kind": "brand_intro", "start": 5.0, "end": 10.0},
            {"id": "s05", "kind": "html", "start": 10.0, "end": 28.0},
            {"id": "s06", "kind": "html", "start": 28.0, "end": 46.0},
            {"id": "s07", "kind": "html", "start": 46.0, "end": 60.0},
        ],
    }
    t0, t1, ids = select_best_shorts_window(tl)
    assert t0 == 10.0
    assert 30.0 <= (t1 - t0) <= 45.0
    assert "s05" in ids and "s06" in ids


def test_subtitle_splits_long_broll_beats():
    from video_engine_v2.subtitles import split_beat_into_cues
    beat = {
        "start": 10.0,
        "end": 22.0,
        "text": "真正讓以太幣 ETF 總額翻正的原因，是另外十檔基金的流出暴縮，白話講是賣壓突然縮手，不是機構全面搶買。",
        "sub": "簡短摘要",
    }
    cues = split_beat_into_cues(beat)
    assert len(cues) >= 3
    assert cues[0][0] == 10.0
    assert abs(cues[-1][1] - 21.98) < 0.05
