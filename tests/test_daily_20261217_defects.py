"""2026-12-17 日報四缺陷回歸：舊品牌、金額標籤、0.00 億、台積電磚牆。"""
from media.broll_query import build_search_queries
from media.branding import ENDING_CTA_TITLE
from media.scene_engine.numbers import extract_numbers
from media.scene_engine.planner import _chart_spec
from media.scene_engine.presentation import _count_up


def test_ending_brand_is_current_channel():
    assert "《幣圈報報》" in ENDING_CTA_TITLE
    assert "幣看深潛" not in ENDING_CTA_TITLE


def test_amount_labels_use_local_context_not_segment():
    text = ("喵，要提醒的是規模：5,900萬美元的買盤，對上ETF四天"
            "7.778億美元的流出，還差一個數量級。")
    spec = _chart_spec(extract_numbers(text), {"text": text})
    labels = [s["label"] for s in spec["series"]]
    assert labels[0] == "買盤"
    assert "流出" in labels[1]


def test_stablecoin_supply_labels_are_distinct():
    text = ("總供給12月6日掉到2,780億美元，是2025年9月以來最低，"
            "到12月11日也只回升到約2,790億美元。穩定幣佔總市值16.5%。")
    spec = _chart_spec(extract_numbers(text), {"text": text})
    labels = [s["label"] for s in spec["series"]]
    assert labels[0] != labels[1]
    assert "金額" not in labels


def test_count_up_never_shows_fake_zero():
    shown = _count_up("7.778 億美元", 7.778e8, 0.01)
    assert not shown.startswith("0.00")
    assert _count_up("7.778 億美元", 7.778e8, 1.0) == "7.778 億美元"


def test_tsmc_broll_query_is_semiconductor():
    queries = build_search_queries("台積電永續合約今日上線 最高20倍槓桿")
    assert queries
    assert "semiconductor" in queries[0] or "chip" in queries[0]
