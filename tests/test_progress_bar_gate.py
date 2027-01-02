"""無意義進度條／假比例條閘門（Hub §26 L64，Mo 2027-01-02）。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts.progress_bar_gate import progress_bar_reasons


def test_count_steps_progress_bar_blocked():
    # iOS Shorts 教訓：「2 層防護」「2 步觸發」畫進度條
    ev = {"scenes": [
        {"scene": 5, "technique": "progress_bar", "data_kind": "count",
         "value": 2, "fill_fraction": 0.65},
        {"scene": 7, "technique": "progress_bar", "data_kind": "steps",
         "value": 2, "fill_fraction": 0.8},
    ]}
    reasons = progress_bar_reasons(ev)
    assert len(reasons) == 2 and all("非比例" in r for r in reasons)


def test_real_share_progress_bar_passes():
    ev = {"scenes": [{"scene": 1, "technique": "progress_bar",
                      "data_kind": "share", "value": 30, "denominator": 100,
                      "unit": "%", "source": "官方統計 2027-01-01",
                      "fill_fraction": 0.30}]}
    assert progress_bar_reasons(ev) == []


def test_fake_fill_and_missing_denominator_blocked():
    fake = {"scenes": [{"scene": 1, "technique": "progress_bar",
                        "data_kind": "percent", "value": 30,
                        "denominator": 100, "unit": "%", "source": "x",
                        "fill_fraction": 0.8}]}
    assert any("假比例" in r for r in progress_bar_reasons(fake))
    nodenom = {"scenes": [{"scene": 1, "technique": "progress_bar",
                           "data_kind": "share", "value": 30,
                           "unit": "%", "source": "x"}]}
    assert any("分母" in r for r in progress_bar_reasons(nodenom))


def test_single_value_and_mixed_unit_bar_blocked():
    single = {"scenes": [{"scene": 1, "technique": "bar_chart",
                          "source": "x",
                          "series": [{"label": "a", "value": 5, "unit": "億"}]}]}
    assert any("單一數值" in r for r in progress_bar_reasons(single))
    mixed = {"scenes": [{"scene": 1, "technique": "bar_chart",
                         "source": "x",
                         "series": [{"label": "a", "value": 5, "unit": "億"},
                                    {"label": "b", "value": 2, "unit": "層"}]}]}
    assert any("共同尺度" in r for r in progress_bar_reasons(mixed))
    ok = {"scenes": [{"scene": 1, "technique": "bar_chart", "source": "x",
                      "series": [{"label": "a", "value": 5, "unit": "億"},
                                 {"label": "b", "value": 2, "unit": "億"}]}]}
    assert progress_bar_reasons(ok) == []
