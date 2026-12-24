"""優化第一階段第2步：fact 產生端接線 report 模式（2026-12-24）。

真實形狀：2026-12-24 日報 cache（visual_slides 文字、無 mdata、
無 facts）＋查證 facts（恐懼指數10、Bitwise流出4,500萬、
11月核心PCE 3.4%、121億選擇權、BTC 47,120 +3.6%）。
正確案例零誤報才算過；report 永不阻擋。
"""
from media.fact_consistency import (
    claims_from_chart_spec, fact_from_semantic_number,
    facts_from_cache_script, report_for_chart_spec,
)

TODAY_CACHE = {
    "cache_date": "2026-12-24",
    "video_title": "121億選擇權聖誕到期！BTC 47,120、恐懼指數只剩10，誰先眨眼？ (2026年12月24日)",
    "visual_slides": [
        {"title": "121億選擇權聖誕到期", "body": "名目價值約121億美元 恐懼指數10，BTC 47,120美元"},
        {"title": "核心通膨3.4%", "body": "美國11月核心PCE年增3.4%（BEA，12月23日）"},
    ],
    "slide_news_details": [
        {"source_news_number": 3, "slide_title": "核心通膨3.4%，GDP成長4.3%",
         "source_title": "November PCE core rose to 3.4% (BEA release 2026-12-23)"},
    ],
}

VERIFIED_FACTS = [
    {"value": 10, "entity": "恐懼貪婪指數", "period": "2026-12-23",
     "source": "alternative.me", "kind": "index"},
    {"value": -4500, "entity": "Bitwise", "period": "2026-12-22",
     "source": "Farside", "unit": "萬美元", "sign": -1, "kind": "amount_usd"},
    {"value": 3.4, "entity": "美國核心PCE", "period": "2026-11",
     "source": "BEA", "unit": "%", "sign": 1, "kind": "percent_change",
     "published_period": "2026-12"},
    {"value": 121, "entity": "比特幣選擇權", "period": "2026-12-25",
     "source": "Deribit", "unit": "億美元", "kind": "amount_usd"},
    {"value": 47120, "entity": "比特幣", "period": "2026-12-24",
     "source": "CoinGecko", "unit": "美元", "kind": "price_usd"},
    {"value": 3.6, "entity": "比特幣", "period": "24h",
     "source": "CoinGecko", "unit": "%", "sign": 1,
     "kind": "percent_change"},
]

CORRECT_SPEC = {"chart_type": "amount_compare", "series": [
    {"label": "恐懼貪婪指數", "value": 10, "display": "10"},
    {"label": "BitwiseETF流出", "value": -4500, "display": "4,500 萬美元"},
    {"label": "11月核心PCE年增", "value": 3.4, "display": "3.4%"},
    {"label": "比特幣選擇權到期", "value": 121, "display": "121 億美元"},
    {"label": "比特幣價格", "value": 47120, "display": "47,120 美元"},
    {"label": "比特幣24小時漲幅", "value": 3.6, "display": "+3.6%"},
]}
NARRATION = ("恐懼貪婪指數12月23日是10，Bitwise流出4,500萬美元，"
             "11月核心PCE年增3.4%，121億美元選擇權到期，"
             "比特幣47,120美元、24小時上漲3.6%")


def test_cache_without_structured_facts_marks_unknowns_not_fabricated():
    out = facts_from_cache_script(TODAY_CACHE)
    assert out["facts"] == [] and out["origin"] == "none"
    assert len(out["unknowns"]) == 2
    assert all(u.startswith("no_structured_fact:") for u in out["unknowns"])


def test_explicit_facts_and_mdata_are_consumed():
    cache = dict(TODAY_CACHE, facts=VERIFIED_FACTS)
    out = facts_from_cache_script(cache)
    assert out["origin"] == "explicit_facts" and len(out["facts"]) == 6
    out = facts_from_cache_script({"mdata": {"fear_greed": 10,
                                             "btc_price_usd": 47120}})
    assert out["origin"] == "mdata" and len(out["facts"]) == 2
    assert out["facts"][0]["period"] == "unknown"  # 缺欄位明標不編造


def test_correct_today_claims_zero_false_positives():
    report = report_for_chart_spec(
        CORRECT_SPEC, segment={"facts": VERIFIED_FACTS},
        narration=NARRATION)
    assert report["blocking"] is False
    assert report["checked"] == 6 and report["unpaired_claims"] == 0
    assert report["reasons"] == [], report["reasons"]


def test_wrong_claims_still_flagged_in_report():
    spec = {"chart_type": "index_gauge", "series": [
        {"label": "恐懼貪婪指數", "value": 12, "display": "12"}]}
    report = report_for_chart_spec(
        spec, segment={"facts": [dict(VERIFIED_FACTS[0], value=12)]},
        narration="恐懼貪婪指數12月23日是10")
    # 同源衍生抓不到（fact 本身錯）；explicit 正確 fact 才抓得到：
    report = report_for_chart_spec(
        {"chart_type": "amount_compare", "series": [
            {"label": "貝萊德ETF流出", "value": -4500,
             "display": "4,500 萬美元"},
            {"label": "12月核心PCE年增", "value": 3.4,
             "display": "3.4%"}]},
        segment={"facts": VERIFIED_FACTS}, narration=NARRATION)
    assert any(r.startswith("entity_label_mismatch")
               for r in report["reasons"])
    assert any(r.startswith("data_month_confused")
               for r in report["reasons"])
    assert report["blocking"] is False


def test_semantic_number_derived_fact_no_false_positive_on_outflow():
    # 正常流出幕：無號金額＋旁白流出，不得誤報方向
    numbers = [{"kind": "amount_usd", "value": 7730, "unit": "萬美元",
                "label_zh": "7,730 萬美元", "context_zh": "BTC現貨ETF淨流出",
                "period": None}]
    spec = {"chart_type": "amount_compare", "series": [
        {"label": "BTC現貨ETF淨流出", "value": 7730,
         "display": "7,730 萬美元"}]}
    report = report_for_chart_spec(
        spec, numbers, segment={},
        narration="BTC現貨ETF 12月22日淨流出7,730萬美元")
    assert report["origin"] == "semantic_numbers"
    assert report["reasons"] == [], report["reasons"]
    assert report["unknown_fields"] >= 2  # period/source unknown 明標


def test_generic_entity_fact_does_not_false_flag_named_label():
    fact = fact_from_semantic_number(
        {"kind": "amount_usd", "value": 830, "unit": "萬美元",
         "context_zh": "ETF流入", "period": None}, {})
    assert fact["entity"] == "ETF流入"
    spec = {"chart_type": "amount_compare", "series": [
        {"label": "貝萊德ETF流入", "value": 830, "display": "830 萬美元"}]}
    report = report_for_chart_spec(
        spec, [{"kind": "amount_usd", "value": 830, "unit": "萬美元",
                "context_zh": "ETF流入", "period": None}],
        segment={}, narration="貝萊德流入830萬美元")
    assert report["reasons"] == [], report["reasons"]


def test_claims_skip_text_rows():
    spec = {"series": [{"label": "重點", "value": None, "display": "文字"},
                       {"label": "恐懼貪婪指數", "value": 10,
                        "display": "10"}]}
    assert len(claims_from_chart_spec(spec)) == 1
