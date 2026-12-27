"""2026-12-27 下午審計：SFX 密度 log 生產接線。

早上審計加了 duration_seconds 參數印 [SFXPlan]，但三個生產呼叫端
（日報 main_renderer、scene_engine renderer、story build_minimal_story）
都沒傳，密度檢查永遠不印、無從稽核。本測試鎖定三處都傳 duration。
"""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_sfx_callers_pass_duration():
    for rel in ("media/main_renderer.py",
                "media/scene_engine/renderer.py",
                "build_minimal_story.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        idx = text.rindex("plan_episode_sfx_cues(")
        snippet = text[idx:idx + 600]
        assert "duration_seconds" in snippet, rel
