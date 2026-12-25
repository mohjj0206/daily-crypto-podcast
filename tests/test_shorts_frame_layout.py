from media.shorts_layout import (FIXED_FRAME_LAYOUT, FRAME_LAYOUTS,
                                 frame_layout_geometry, pick_frame_layout)

def test_frame_layout_fixed_grok_no_rotation():
    # Mo 2026-12-25 定版：固定 GROK 版型，連跑多次皆 grok_panel_stage，
    # 不受歷史/seed 影響（上一集是 grok 也照樣選 grok）。
    hist, picks = [], []
    for i in range(40):
        p = pick_frame_layout(hist, seed=f"ep{i}-topic{i}")
        picks.append(p); hist.append(p)
    assert picks == ["grok_panel_stage"] * 40
    assert FIXED_FRAME_LAYOUT == "grok_panel_stage"
    for name in FRAME_LAYOUTS:
        assert pick_frame_layout([name], seed="x") == "grok_panel_stage"
    assert pick_frame_layout(None) == "grok_panel_stage"
    assert pick_frame_layout([], kind="data", seed="y") == "grok_panel_stage"

def test_frame_layout_geometry_safe_and_distinct():
    seen = set()
    for name in FRAME_LAYOUTS:
        g = frame_layout_geometry(name)
        cx, cy, cw, ch = g["card"]
        # grok_panel_stage 照 GROK 原始參數面板 48..1032，寬度例外；
        # 其餘骨架維持右側 UI 安全區 x<=920。
        assert cx + cw <= (1032 if name == "grok_panel_stage" else 920)
        assert cy + ch <= 1620
        assert g["subtitle_y"] <= 1600
        seen.add((g["host"], g["card"], g["title"]))
    assert len(seen) == len(FRAME_LAYOUTS) >= 8
