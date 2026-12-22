from collections import Counter
from media.shorts_layout import FRAME_LAYOUTS, frame_layout_geometry, pick_frame_layout

def test_frame_layouts_rotate_no_adjacent_repeat():
    hist, picks = [], []
    for i in range(40):
        p = pick_frame_layout(hist, seed=f"ep{i}-topic{i}")
        picks.append(p); hist.append(p)
    assert all(a != b for a, b in zip(picks, picks[1:]))
    counts = Counter(picks)
    assert set(counts) == set(FRAME_LAYOUTS)
    assert max(counts.values()) - min(counts.values()) <= 2

def test_frame_layout_geometry_safe_and_distinct():
    seen = set()
    for name in FRAME_LAYOUTS:
        g = frame_layout_geometry(name)
        cx, cy, cw, ch = g["card"]
        assert cx + cw <= 920 and cy + ch <= 1620
        assert g["subtitle_y"] <= 1600
        seen.add((g["host"], g["card"], g["title"]))
    assert len(seen) == len(FRAME_LAYOUTS) >= 8

def test_previous_layout_never_repeats():
    for name in FRAME_LAYOUTS:
        assert pick_frame_layout([name], seed="x") != name
