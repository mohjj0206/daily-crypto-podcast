"""同幕標題文字重複三次修復（Mo 2026-12-24 09:17 截圖）。

今天日報「假期先別追價」標題條＋highlighter 黃條＋白字同文、
「三個方向不一致」標題＋callout 同文。overlay 不得重畫
slide_title；strict gate 掃同幕上畫面文字重複硬擋。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from media.strict_review_gate import duplicate_on_screen_text_reasons
from media.v2_overlay import (
    _distinct_overlay_text, _norm_text, _overlay_label)


def test_triple_same_text_flagged():
    scenes = [{"slide_title": "假期先別追價",
               "label": "假期先別追價",
               "headline": "假期先別追價"}]
    reasons = duplicate_on_screen_text_reasons(scenes, "daily")
    assert len(reasons) == 1 and "x3" in reasons[0]


def test_title_plus_callout_same_text_flagged():
    scenes = [{"slide_title": "三個方向不一致",
               "callout": "三個方向不一致"}]
    assert duplicate_on_screen_text_reasons(scenes, "daily")


def test_chapter_title_alias_exempt():
    # 章節名與標題 legit 同文、title_zh 別名：只算標題槽一次
    scenes = [{"slide_title": "保管功課", "title_zh": "保管功課",
               "chapter": "保管功課"}]
    assert duplicate_on_screen_text_reasons(scenes, "daily") == []


def test_chapter_differs_from_title_not_flagged():
    scenes = [{"slide_title": "假期先別追價", "chapter": "保管功課",
               "label": "恐懼指數 10"}]
    assert duplicate_on_screen_text_reasons(scenes, "daily") == []


def test_overlay_label_never_repeats_title():
    scene = {"slide_title": "假期先別追價", "numbers": []}
    assert _overlay_label(scene) == ""
    scene = {"slide_title": "假期先別追價",
             "numbers": [{"label_zh": "假期先別追價",
                          "context_zh": "流動性薄"}]}
    assert _overlay_label(scene) == "流動性薄"


def test_distinct_text_normalizes_punctuation():
    scene = {"slide_title": "三個方向不一致"}
    assert _distinct_overlay_text(
        scene, ["三個方向，不一致", "ETF 資金未回"]) == "ETF 資金未回"
    assert _norm_text("假期 先別追價") == _norm_text("假期先別追價")
