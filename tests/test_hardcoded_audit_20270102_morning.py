"""2027-01-02 早上審計：折線技巧75-81 生產接線。

根因：charts 富折線與 presentation trend 池都存在，但 planner
從不產 line_trend/is_trend/time_label；帶 events 的折線又被
classify_data 先判 events；presentation 舊畫法 values/vmax 無
刻度單位、負值出框；quality gate 沒附證據就繞過。
"""
from media.scene_engine.planner import _chart_spec, _line_trend_spec
from media.scene_engine.presentation import classify_data, choose_presentation
from scripts.quality_gate import quality_gate_reasons, REQUIRED_CHECKS


def _facts():
    return [
        {"value": 4.54, "entity": "比特幣ETF淨流入", "period": "2026-10",
         "source": "Farside", "unit": "億美元", "sign": 1,
         "kind": "amount_usd"},
        {"value": 62, "entity": "比特幣ETF淨流入", "period": "2026-11",
         "source": "Farside", "unit": "億美元", "sign": -1,
         "kind": "amount_usd"},
        {"value": 2.817, "entity": "比特幣ETF淨流入", "period": "2026-12",
         "source": "Farside", "unit": "億美元", "sign": 1,
         "kind": "amount_usd"},
    ]


def test_facts_three_periods_make_line_trend():
    seg = {"facts": _facts(), "text": "ETF 資金流向",
           "chart_events": [{"point_index": 1, "label_zh": "11月流出"}]}
    spec = _line_trend_spec(seg, "幣圈報報整理")
    assert spec["chart_type"] == "line_trend" and spec["is_trend"]
    assert [p["value"] for p in spec["points"]] == [4.54, -62, 2.817]
    assert spec["series"][1]["time_label"] == "2026-11"
    assert spec["y_unit"] == "億美元" and spec["events"]
    assert classify_data(spec) == "trend"  # events 不得搶分類
    full = _chart_spec([], seg)
    assert full["chart_type"] == "line_trend" and len(full["series"]) == 3


def test_unknown_source_or_two_periods_no_fabricated_trend():
    seg = {"facts": _facts()[:2]}
    assert _line_trend_spec(seg, "x") is None
    bad = _facts()
    for f in bad:
        f["source"] = "unknown"
    assert _line_trend_spec({"facts": bad}, "x") is None


def test_trend_pool_reachable_and_rotates():
    spec = _line_trend_spec({"facts": _facts()}, "x")
    seen = set()
    history = []
    for _ in range(12):
        pick = choose_presentation(dict(spec), history)
        seen.add(pick["chart_type"])
        history.append({"combos": [pick["combo"]]})
    assert "line_trend" in seen  # 真選得到，不是寫死第一個


def test_declared_line_chart_without_evidence_blocked():
    ev = {"self_score": 95, "line": "weekly",
          "checks": {k: True for k in REQUIRED_CHECKS}}
    ev["checks"]["dual_host_qa"] = True
    ev["checks"]["line_chart"] = True
    assert any("line_chart_evidence" in r
               for r in quality_gate_reasons(ev))
