import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.narration_rules import check_joke_flavor
from media import audio


def test_solo_metaphor_marker_not_banter():
    # 2026-12-27 日報形狀：女長段播報＋男單人比喻加標記，不計鬥嘴。
    t = ("女：比特幣今天跌百分之一，ETF今年淨流出七十四點五億美元，"
         "可能第一次整年是負的，數字比去年整年還要大。\n"
         "男：汪，這就像餐廳還開著，熟客卻一個一個把會員卡退掉。[[鬥嘴]]\n"
         "女：喵，今天看三件事。")
    r = check_joke_flavor(t, line="daily")
    assert r["counts"]["banter"] == 0
    assert r["invalid_banter_markers"] == 1 and not r["ok"]


def test_bgm_seed_varies_pick(tmp_path):
    for name in ("custom_bgm.mp3", "custom_bgm2.mp3",
                 "custom_bgm3.mp3"):
        (tmp_path / name).write_bytes(b"x")
    picks = {audio.pick_bgm_track(str(tmp_path), line="shorts",
                                  seed_text=f"episode-{i}")
             for i in range(12)}
    assert len(picks) >= 2  # seed 逐集不同，不再永遠同一首


def test_sfx_plan_density_log(capsys):
    cues = audio.plan_episode_sfx_cues(
        [float(i * 5) for i in range(1, 13)],
        scene_roles=["hook"] * 12, duration_seconds=60.0)
    assert cues
    assert "[SFXPlan]" in capsys.readouterr().out
