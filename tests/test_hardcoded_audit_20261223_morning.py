"""2026-12-23 早上寫死審計回歸測試。

修：Revideo TSX 從未消費 technique（選了畫不出來）、
_technique_payload 產線寫死 book、book slides 無 chart 供給、
pick_asset 同標籤永遠同一張、獨立 Shorts 骨架 repo 零呼叫。
"""
import json
import pathlib
import subprocess
import sys
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_tsx_consumes_technique():
    src = (ROOT / "revideo_engine/src/scenes/episode.tsx").read_text(
        encoding="utf-8")
    assert "scene.technique?.chartType" in src
    assert "techniqueLayoutMap" in src
    assert "overlayTechniques" in src
    # 技巧只在原生幕且資料齊備時改分支，不硬畫空圖
    assert "techniqueDataReady" in src


def test_technique_payload_line_not_hardcoded_book():
    src = (ROOT / "media/revideo_renderer.py").read_text(encoding="utf-8")
    assert 'choose_for_line("book", spec)' not in src
    assert "resolve_story_line" in src


def test_chart_synthesized_from_cards():
    from media.revideo_renderer import _chart_from_cards
    out = _chart_from_cards([
        {"label": "甲", "value": "1,200"}, {"label": "乙", "value": 5},
        {"label": "丙", "value": "無"}])
    assert [p["value"] for p in out["points"]] == [1200.0, 5.0]
    assert _chart_from_cards([{"label": "甲", "value": 1}])["points"] == []


def test_pick_asset_rotates_with_history(monkeypatch):
    import media.grok_asset_catalog as g
    catalog = [{"path": f"assets/x/btc_{i}.jpg", "tags": ["btc"]}
               for i in range(4)]
    monkeypatch.setattr(g, "load_catalog", lambda repo=".": catalog)
    history, picks = [], []
    for i in range(20):
        pick = g.pick_asset(["btc"], history=history, seed=f"ep{i}")
        picks.append(pick["path"])
        history.append(pick["path"])
    assert len(set(picks)) >= 3, Counter(picks)
    assert all(a != b for a, b in zip(picks, picks[1:])), picks


def test_shorts_frame_layout_cli(tmp_path):
    hist = tmp_path / "hist.json"
    hist.write_text(json.dumps({"history": ["classic_studio"] * 3}),
                    encoding="utf-8")
    layouts = []
    for i in range(16):
        out = subprocess.run(
            [sys.executable,
             str(ROOT / "scripts/pick_shorts_frame_layout.py"),
             "--history", str(hist), "--seed", f"2026-12-23-ep{i}",
             "--record"],
            capture_output=True, text=True, cwd=ROOT, check=True)
        data = json.loads(out.stdout.strip().splitlines()[-1])
        assert data["geometry"]["title"]
        layouts.append(data["layout"])
    assert layouts[0] != "classic_studio"
    assert all(a != b for a, b in zip(layouts, layouts[1:])), layouts
    assert len(set(layouts)) >= 5, Counter(layouts)
