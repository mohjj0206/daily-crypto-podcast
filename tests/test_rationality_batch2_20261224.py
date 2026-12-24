"""合理性第二批回歸（Mo 2026-12-24 13:21 十張截圖、13:22 把關定調）。"""
from media.rationality_gate import (
    box_content_ok, clean_display_text, english_split_in_lines,
    format_display_value, internal_quality_gate, layout_collision_reasons,
    multi_box_eligible, radar_eligible, sanitize_series,
    scene_rationality_reasons, vs_eligible, wrap_protect_english)
from media.scene_engine.presentation import choose_presentation
from media.strict_review_gate import internal_quality_gate as gate2


PCE = [{"label": "11月PCE年增", "value": 3.8, "display": "+3.8%"},
       {"label": "11月核心PCE年增", "value": 3.4, "display": "+3.4%"},
       {"label": "11月核心PCE月增", "value": 0.2, "display": "+0.2%"}]


def test_radar_three_mixed_values_rejected():
    assert not radar_eligible(PCE)
    spec = {"title_zh": "漲跌幅比較", "series": PCE}
    for _ in range(5):
        assert choose_presentation(spec, [])["chart_type"] != "radar"


def test_radar_five_same_unit_ok():
    rows = [{"label": f"維度{i}年增", "value": i + 1} for i in range(5)]
    assert radar_eligible(rows)


def test_fragment_boxes_rejected():
    frag = [{"label": "現貨比特幣ETF淨流出"},
            {"label": "再看機構的錢"}, {"label": "方向還沒轉"}]
    assert not multi_box_eligible(frag)
    good = [{"label": "Deribit", "value": 76, "display": "76%"},
            {"label": "OKX", "value": 13.5, "display": "13.5億"},
            {"label": "Bybit", "value": 7, "display": "7億多"}]
    assert multi_box_eligible(good)


def test_duplicate_bar_labels_and_derived_percent():
    rows = [{"label": "比特幣價格", "value": 47120, "role": "現價"},
            {"label": "比特幣價格", "value": 60000, "role": "最大痛點"},
            {"label": "差距漲幅", "value": 27, "display": "+27%"}]
    out = sanitize_series(rows)
    assert [r["label"] for r in out] == ["現價比特幣價格",
                                         "最大痛點比特幣價格"]


def test_english_never_split():
    lines = wrap_protect_english("Deribit佔比76%", 6)
    assert any("Deribit" in ln for ln in lines)
    assert not english_split_in_lines(lines)
    assert english_split_in_lines(["Deribi", "t佔比"])


def test_duplicate_number_flagged():
    scene = {"slide_title": "漲價恐懼更深",
             "series": [{"label": "BTC漲幅", "value": 3.6,
                         "display": "+3.6%"},
                        {"label": "", "value": 3.6, "display": "3.6"}]}
    assert any("duplicate_number" in r
               for r in scene_rationality_reasons(scene))


def test_empty_boxes_rejected():
    assert not box_content_ok("汪")
    assert not box_content_ok("本集重點")
    assert not box_content_ok("")
    assert box_content_ok("ETF淨流出")
    scene = {"boxes": [{"text": "汪"}, {"text": "本集重點"}]}
    assert sum("empty_box" in r
               for r in scene_rationality_reasons(scene)) == 2


def test_vs_empty_rejected():
    assert not vs_eligible([{"label": "大家的直覺"},
                            {"label": "鏈上的現實"}])
    assert vs_eligible([{"label": "直覺", "display": "恐懼10"},
                        {"label": "鏈上", "display": "淨流出"}])


def test_layout_collision():
    assert layout_collision_reasons([(100, 100, 500, 300)],
                                    title_rect=(50, 50, 600, 150))
    assert not layout_collision_reasons([(100, 200, 500, 300)],
                                        title_rect=(50, 50, 600, 150))


def test_scientific_and_zero():
    assert format_display_value(1.21e10) == "121 億"
    assert clean_display_text("1.21e+10") == "121 億"
    scene = {"series": [{"label": "到期", "value": 1.21e10,
                         "display": "1.21e+10"},
                        {"label": "48小時", "value": 0,
                         "display": "0美元"}]}
    reasons = scene_rationality_reasons(scene)
    assert any("scientific" in r for r in reasons)
    assert any("zero_value" in r for r in reasons)
    assert len(sanitize_series(scene["series"])) == 1


def test_internal_quality_gate_blocks_send():
    bad = [{"chart_type": "radar", "series": PCE}]
    result = internal_quality_gate(bad)
    assert not result["passed"] and not result["send_to_mo"]
    assert result["action"] == "fix_internally_do_not_send"
    assert gate2(bad)["send_to_mo"] is False
    good = [{"slide_title": "ETF流出",
             "series": [{"label": "BTC ETF", "value": 7730,
                         "display": "7,730萬美元"}]}]
    assert internal_quality_gate(good)["passed"]
