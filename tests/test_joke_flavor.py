import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.narration_rules import (
    JOKE_FLAVOR_RULE, check_joke_flavor, count_joke_flavor,
    strip_joke_markers)
from scripts.joke_bank import load_bank, pick_jokes


def test_daily_pass():
    t = "梗一[[鬥嘴]]梗二[[鬥嘴]]梗三[[鬥嘴]]冷[[冷笑話]]"
    r = check_joke_flavor(t, line="daily")
    assert r["ok"] and r["counts"]["banter"] == 3


def test_daily_missing_blocks():
    r = check_joke_flavor("只有正經播報", line="daily")
    assert not r["ok"] and r["missing"] == {"banter": 3, "cold_joke": 1}


def test_solo_and_book():
    assert check_joke_flavor("a[[笑話梗]]b[[笑話梗]]", line="solo")["ok"]
    assert check_joke_flavor("a[[鬥嘴]]b[[鬥嘴]]", line="book_chapter")["ok"]
    assert not check_joke_flavor("a[[鬥嘴]]", line="book_chapter")["ok"]


def test_strip_markers():
    assert strip_joke_markers("梗[[鬥嘴]]冷[[冷笑話]]") == "梗冷"


def test_rule_mentions_taiwan_and_no_explain():
    assert "台灣" in JOKE_FLAVOR_RULE and "不解釋" in JOKE_FLAVOR_RULE


def test_bank_30_and_rotation():
    bank = load_bank()
    assert len(bank) == 30
    picks = pick_jokes(3, used_ids=[bank[0]["id"]])
    assert bank[0]["id"] not in [p["id"] for p in picks]
