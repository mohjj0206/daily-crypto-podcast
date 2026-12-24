"""優化第一階段第一步：結構化事實一致性檢查回歸測試（2026-12-24）。

測試形狀取自 2026-12-24 日報真實事故：恐懼貪婪指數 10（12/23，
alternative.me）、Bitwise 流出誤標貝萊德、11 月核心 PCE 年增
3.4%（BEA 12/23 公布）、121 億美元比特幣選擇權 12/25 到期
（Deribit 約佔 76%）、BTC 24h 約 +3.6%。
Bitwise 12/22 流出 4,500 萬美元、貝萊德流入 830 萬美元
（逐幕證據 scene20）。
"""
from media.fact_consistency import (
    Fact, check_claim_against_fact, check_scene_still,
    fact_consistency_report, frame_luminance_stats, scene_still_report,
    validate_fact_schema,
)

FNG_FACT = Fact(value=10, entity="恐懼貪婪指數", period="2026-12-23",
                source="alternative.me", unit="", sign=0, kind="index")
PCE_FACT = Fact(value=3.4, entity="美國核心PCE", period="2026-11",
                source="BEA", unit="%", sign=1, kind="percent_change",
                published_period="2026-12")
OPTIONS_FACT = Fact(value=121, entity="比特幣選擇權",
                    period="2026-12-25", source="Deribit",
                    unit="億美元", sign=0, kind="amount_usd")


def test_index_value_grabbed_from_date_is_flagged():
    # 事故形狀：旁白「12月23日是10」，畫面誤抓 12。
    reasons = check_claim_against_fact(FNG_FACT, {
        "label": "恐懼貪婪指數", "display": "12", "value": 12,
        "narration": "恐懼貪婪指數12月23日是10，市場極度恐懼"})
    assert any(r.startswith("value_mismatch") for r in reasons)
    assert any(r.startswith("suspected_date_number_grabbed")
               for r in reasons)


def test_index_correct_value_passes():
    assert check_claim_against_fact(FNG_FACT, {
        "label": "恐懼貪婪指數", "display": "10", "value": 10,
        "narration": "恐懼貪婪指數12月23日是10"}) == []


def test_entity_label_mismatch_bitwise_vs_blackrock():
    fact = Fact(value=-4500, entity="Bitwise", period="2026-12-22",
                source="Farside", unit="萬美元", sign=-1,
                kind="amount_usd")
    narration = "貝萊德那檔12月22日反而流入830萬美元，但Bitwise那檔流出4,500萬美元"
    reasons = check_claim_against_fact(fact, {
        "label": "貝萊德ETF流出", "display": "4,500 萬美元",
        "value": -4500, "narration": narration})
    assert any(r.startswith("entity_label_mismatch") for r in reasons)
    assert check_claim_against_fact(fact, {
        "label": "BitwiseETF流出", "display": "4,500 萬美元",
        "value": -4500, "narration": narration}) == []


def test_data_month_confused_with_published_month():
    reasons = check_claim_against_fact(PCE_FACT, {
        "label": "12月核心PCE年增", "display": "3.4%", "value": 3.4,
        "narration": "12月23日公布，11月核心PCE年增3.4%"})
    assert any(r.startswith("data_month_confused_with_published_month")
               for r in reasons)
    assert check_claim_against_fact(PCE_FACT, {
        "label": "11月核心PCE年增", "display": "3.4%", "value": 3.4,
        "narration": "11月核心PCE年增3.4%"}) == []


def test_sign_opposite_to_narration_direction():
    fact = Fact(value=3.6, entity="比特幣", period="24h",
                source="CoinGecko", unit="%", sign=1,
                kind="percent_change")
    reasons = check_claim_against_fact(fact, {
        "label": "比特幣24小時漲幅", "display": "-3.6%", "value": -3.6,
        "narration": "比特幣24小時上漲3.6%"})
    assert any(r.startswith("sign_direction_mismatch") for r in reasons)
    assert any(r.startswith("narration_direction_vs_display_sign")
               for r in reasons)
    assert check_claim_against_fact(fact, {
        "label": "比特幣24小時漲幅", "display": "+3.6%", "value": 3.6,
        "narration": "比特幣24小時上漲3.6%"}) == []


def test_options_amount_claim_passes():
    assert check_claim_against_fact(OPTIONS_FACT, {
        "label": "比特幣選擇權到期", "display": "121 億美元",
        "value": 121,
        "narration": "12月25日約121億美元比特幣選擇權到期"}) == []


def test_fact_schema_validation():
    assert validate_fact_schema(FNG_FACT) == []
    reasons = validate_fact_schema({"value": 120, "kind": "index"})
    assert "fact_missing_field:entity" in reasons
    assert "fact_index_out_of_range" in reasons


def test_report_mode_never_blocks():
    report = fact_consistency_report([(FNG_FACT, {
        "label": "恐懼貪婪指數", "display": "12", "value": 12,
        "narration": "恐懼貪婪指數12月23日是10"})])
    assert report["mode"] == "report"
    assert report["blocking"] is False
    assert report["checked"] == 1
    assert report["reasons"]


def test_scene_still_near_white_and_flat_grey():
    white = frame_luminance_stats([(252, 252, 252)] * 100)
    assert any(r.startswith("near_white_scene") for r in
               check_scene_still({"luminance": white}))
    grey = frame_luminance_stats([(128, 128, 128)] * 100)
    assert any(r.startswith("flat_blank_scene") for r in
               check_scene_still({"luminance": grey}))
    normal = frame_luminance_stats(
        [(20, 30, 60), (240, 200, 40), (200, 60, 60), (240, 240, 240)] * 25)
    assert check_scene_still({"luminance": normal}) == []


def test_scene_still_single_value_chart_and_duplicate_labels():
    reasons = check_scene_still({"chart_spec": {
        "chart_type": "bar_compare",
        "series": [{"label": "恐懼貪婪指數", "value": 10}]}})
    assert any(r.startswith("single_value_chart") for r in reasons)
    # index_gauge 單值有意義，不得誤擋
    assert check_scene_still({"chart_spec": {
        "chart_type": "index_gauge",
        "series": [{"label": "恐懼貪婪指數", "value": 10}]}}) == []
    reasons = check_scene_still({"chart_spec": {
        "chart_type": "bar_compare",
        "series": [{"label": "漲跌幅", "value": 3.6},
                   {"label": "漲跌幅", "value": 2.5},
                   {"label": "漲跌幅", "value": 3.4}]}})
    assert any(r.startswith("duplicate_series_labels") for r in reasons)


def test_scene_still_storyboard_duplicate_frames():
    reasons = check_scene_still(
        {"storyboard_frames": ["選擇權到期", "選擇權到期", "選擇權到期"]})
    assert any(r.startswith("storyboard_duplicate_frames")
               for r in reasons)
    assert check_scene_still(
        {"storyboard_frames": ["到期金額", "最大痛點", "誰先眨眼"]}) == []
    report = scene_still_report([{"storyboard_frames": ["同題", "同題"]}])
    assert report["blocking"] is False and report["reasons"]
