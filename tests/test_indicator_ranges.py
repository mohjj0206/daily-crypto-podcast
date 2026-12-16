"""指標判讀範圍＋新手友善驗證（Mo 2026-12-16 18:57）。"""
from media.indicator_ranges import (
    GLOSSARY, INDICATORS, check_glossary_first_use, classify,
    draw_range_bar, explain_sentence,
)


def test_classify_zones():
    assert classify("mvrv", 0.875) == "低估"
    assert classify("mvrv", 0.7) == "深度低估"
    assert classify("mvrv", 3.6) == "頂部區"
    assert classify("mvrv_zscore", -0.21) == "超賣/底部區"
    assert classify("mvrv_zscore", 7.5) == "頂部區"
    assert classify("nupl", -0.143) == "投降"
    assert classify("fear_greed", 6) == "極端恐懼"
    assert classify("supply_loss_pct", 61.6) == "熊市末段條件"
    assert classify("funding_rate", -0.01) == "空頭擁擠"
    assert classify("sopr", 0.93) == "投降"


def test_every_indicator_has_zones_and_plain():
    assert len(INDICATORS) >= 12
    for key, ind in INDICATORS.items():
        assert ind["zones"] and ind["plain"] and ind["explain"], key
        lo, hi = ind["scale"]
        assert ind["zones"][0][0] == lo and ind["zones"][-1][1] == hi, key


def test_explain_sentence_has_range():
    s = explain_sentence("mvrv", 0.875)
    assert "0.875" in s and "低估" in s and "賠錢" in s


def test_glossary_first_use():
    # Mo 18:59：一般名詞不強制解釋，不警告
    nouns = check_glossary_first_use("今天 ETF 流出，質押隊伍變長，清算放大。")
    assert nouns["ok"] and not nouns["unexplained"]
    # 範圍型指標只講數字未講區間才警告
    bad = check_glossary_first_use("MVRV 來到 0.875，恐懼貪婪指數 6。")
    assert not bad["ok"] and "MVRV" in bad["unexplained"]
    good = check_glossary_first_use(
        "MVRV 0.875，低於1代表大家平均賠錢，在低估區間；"
        "恐懼貪婪指數 6，低於10是極度悲觀。")
    assert good["ok"], good
    assert len(GLOSSARY) >= 25  # 術語表保留作參考


def test_range_bar_draws():
    from PIL import Image
    img = Image.new("RGB", (1280, 720), (10, 16, 32))
    draw_range_bar(img, (64, 560, 1216, 700), "mvrv", 0.875)
    colors = img.crop((64, 600, 1216, 660)).getcolors(100000)
    assert colors and len(colors) > 5  # 區間色帶＋標記真的畫了


def test_narration_rule_wired():
    from scripts.narration_rules import (
        BEGINNER_FRIENDLY_RULE, check_beginner_friendly)
    assert "新手" in BEGINNER_FRIENDLY_RULE
    assert "不要求解釋" in BEGINNER_FRIENDLY_RULE
    assert not check_beginner_friendly("MVRV 來到 0.875。")["ok"]
