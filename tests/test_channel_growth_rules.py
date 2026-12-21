"""頻道成長規則（2026-12-15）：標題前置、開頭結論先行、選題優先序。"""
import script_writer as sw


def test_title_frontload_number_ok():
    assert sw.check_title_frontload("槓桿洗掉一百億美元！比特幣47,995美元")["ok"]


def test_title_frontload_conflict_ok():
    assert sw.check_title_frontload("價格沒動，槓桿卻被洗掉？")["ok"]


def test_title_frontload_buried_number_fails():
    result = sw.check_title_frontload("今天來聊聊市場最近的一些重要變化與觀察重點整理")
    assert not result["ok"] and result["reason"]


def test_opening_conclusion_first_with_number():
    script = "男：[SLIDE_1]先講結論，比特幣跌到47,995美元，槓桿洗掉一百億。"
    assert sw.check_opening_conclusion_first(script)["ok"]


def test_opening_without_number_warns():
    script = "男：[SLIDE_1]大家好，今天天氣不錯，我們慢慢聊聊市場的故事。"
    assert not sw.check_opening_conclusion_first(script)["ok"]


def test_select_packaging_prefers_frontloaded():
    candidates = [
        {"title": "今天來聊聊市場最近的一些重要變化", "hook": "今天來聊聊"},
        {"title": "比特幣跌破四萬八，誰在賣？", "hook": "比特幣跌破四萬八"},
    ]
    chosen = sw.select_packaging_title(candidates)
    assert chosen["title"].startswith("比特幣跌破")


def test_packaging_check_growth_warnings_nonblocking():
    check = sw.build_packaging_check(
        "今天來聊聊市場最近的一些重要變化",
        "男：[SLIDE_1]大家好，今天慢慢聊聊市場的故事與背景。",
    )
    assert check["growth_warnings"]
    assert "title_frontload" in check and "opening_conclusion_first" in check


def test_rules_text_present():
    assert "前 30 秒" in sw.OPENING_CONCLUSION_RULE
    assert "前 15 字" in sw.TITLE_FRONTLOAD_RULE


def test_subscribe_cta_rule_and_check():
    from scripts.narration_rules import SUBSCRIBE_CTA_RULE, check_subscribe_cta
    assert "第一個小回報" in SUBSCRIBE_CTA_RULE
    assert "結尾複習" in SUBSCRIBE_CTA_RULE
    assert check_subscribe_cta("訂閱我們，結尾再訂閱一次")["ok"]
    assert not check_subscribe_cta("完全沒提")["ok"]
    assert check_subscribe_cta("訂閱跟上", is_shorts=True)["ok"]
