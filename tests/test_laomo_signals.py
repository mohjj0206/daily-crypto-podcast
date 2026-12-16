"""老莫訊號表離線測試：新鮮度鐵則與交叉比對結論規則（不打網路）。"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from data.laomo_signals import Signal, cross_check, render_markdown


def make(key, category, bias, age_hours=0, error=None):
    sig = Signal(key, key, category, "daily_market")
    sig.value = "1.0"
    sig.bias = bias
    sig.as_of = datetime.now(timezone.utc) - timedelta(hours=age_hours)
    sig.source = "test"
    sig.error = error
    return sig


def test_stale_signal_excluded_from_scoring():
    fresh = [make(f"a{i}", "A_price", 1.0) for i in range(3)]
    stale = make("stale", "B_onchain", -2.0, age_hours=100)  # 超過 36h 門檻
    result = cross_check(fresh + [stale])
    assert stale.status == "過期（排除）"
    assert stale.to_dict()["bias"] is None
    assert "B_onchain" not in result["categories"]


def test_unreadable_signal_marked_unverified():
    sig = make("x", "A_price", None, error="TimeoutError: timed out")
    assert sig.status == "未驗證（讀不到）"
    assert not sig.fresh


def test_insufficient_data_no_verdict():
    signals = [make("a", "A_price", 2.0), make("b", "B_onchain", 2.0)]
    result = cross_check(signals)
    assert result["enough_data"] is False
    assert "不下方向判斷" in result["verdict"]


def test_three_categories_agree_gives_direction():
    signals = []
    for cat in ["A_price", "B_onchain", "D_flows", "E_sentiment"]:
        signals += [make(f"{cat}{i}", cat, 1.2) for i in range(2)]
    result = cross_check(signals)
    assert result["enough_data"] is True
    assert "偏多" in result["verdict"]
    assert result["confidence"] == "高"


def test_divergence_reported_not_forced():
    signals = []
    for cat, bias in [("A_price", -1.5), ("F_macro", -1.0), ("B_onchain", 1.5),
                      ("E_sentiment", 1.4), ("C_derivatives", 0.0), ("D_flows", 0.1)]:
        signals += [make(f"{cat}{i}", cat, bias) for i in range(2)]
    result = cross_check(signals)
    assert "分歧" in result["verdict"]
    assert result["agree_positive"] and result["agree_negative"]


def test_markdown_lists_exclusions():
    signals = [make("a", "A_price", 1.0),
               make("gone", "F_macro", None, error="TimeoutError: timed out")]
    md = render_markdown(signals, cross_check(signals))
    assert "排除清單" in md and "gone" in md
