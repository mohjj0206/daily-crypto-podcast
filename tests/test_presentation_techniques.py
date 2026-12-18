from presentation_techniques import FORMAT_APPLICATION, OBJECTIFICATION, validate_scene

GOOD = dict(format="daily", data_type="ratio", objectification="waffle_100",
            narration_aligned=True, reveal="stepwise_with_narration",
            kicker="01 佔比", headline="現金類佔73%", label_source="Tether Q3 2026/9/30",
            host_width_ratio=0.15, label_font_px=32, transition="hard_cut")

def test_all_formats_covered():
    assert set(FORMAT_APPLICATION) == {"daily", "book_deep_dive", "miaodong",
                                       "shorts", "beginner_course", "laomo"}

def test_objectification_mapping():
    assert OBJECTIFICATION["ratio"] == "waffle_100"
    assert OBJECTIFICATION["process"] == "steps_highlight"

def test_good_scene_passes():
    assert validate_scene(GOOD) == []

def test_filler_and_cover_rejected():
    bad = dict(GOOD, narration_aligned=False, subtitle_covers=True, host_width_ratio=0.5)
    v = validate_scene(bad)
    assert len(v) == 3
