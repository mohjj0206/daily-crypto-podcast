from media.strict_review_gate import duplicate_on_screen_text_reasons, enforce_strict_review_gate
import pytest

def test_title_triple_repeat_caught():
    scenes=[{"slide_title":"假期先別追價","headline":"假期先別追價","label":"假期先別追價"}]
    r=duplicate_on_screen_text_reasons(scenes,"daily")
    assert len(r)==1 and r[0].startswith("duplicate_on_screen_text")

def test_title_plus_callout_same_text_caught():
    scenes=[{"slide_title":"三個方向不一致","callout":"三個方向不一致"}]
    assert len(duplicate_on_screen_text_reasons(scenes))==1

def test_title_slot_aliases_count_once():
    scenes=[{"slide_title":"保管功課","chapter":"保管功課","title_zh":"保管功課"}]
    assert duplicate_on_screen_text_reasons(scenes)==[]

def test_chapter_differs_from_title_ok():
    scenes=[{"slide_title":"假期先別追價","chapter":"保管功課","label":"恐懼指數 10"}]
    assert duplicate_on_screen_text_reasons(scenes)==[]

def test_enforce_blocks_even_unlisted():
    with pytest.raises(RuntimeError):
        enforce_strict_review_gate(scenes=[{"slide_title":"假期先別追價","headline":"假期先別追價"}],privacy="unlisted")
