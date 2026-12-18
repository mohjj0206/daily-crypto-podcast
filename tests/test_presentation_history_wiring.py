"""各線版型歷史寫入接線回歸測試（Mo 2026-12-18 收尾）。

證明：產出完成點呼叫 record_line_episode_best_effort 後，歷史檔
有新紀錄，且下一集 choose_for_line 避開上一集 combo；test 產出
不寫；寫入失敗不擋片（best-effort）。
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from media.presentation_capability import (
    TUTORIAL_CHART_TECHNIQUES, choose_for_line,
    record_line_episode_best_effort, reset_line_episode)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = {"title_zh": "三方比較", "series": [
    {"label": "甲", "value": 120.0, "display": "120"},
    {"label": "乙", "value": 80.0, "display": "80"},
    {"label": "丙", "value": 45.0, "display": "45"}]}


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("RECORD_PRESENTATION_HISTORY", raising=False)
    monkeypatch.delenv("TEST_MODE", raising=False)
    yield
    reset_line_episode()


def _history_file(tmp_path, monkeypatch, line):
    path = tmp_path / f"presentation_history_{line}.json"
    monkeypatch.setenv(f"PRESENTATION_HISTORY_{line.upper()}_PATH",
                       str(path))
    return path


def _choose(line):
    if line == "tutorial":
        return choose_for_line(line, SPEC,
                               techniques=TUTORIAL_CHART_TECHNIQUES)
    return choose_for_line(line, SPEC)


@pytest.mark.parametrize(
    "line", ["story", "book", "shorts", "laomo", "tutorial"])
def test_completion_record_then_next_episode_avoids(
        tmp_path, monkeypatch, line):
    path = _history_file(tmp_path, monkeypatch, line)
    reset_line_episode(line)
    pick1 = _choose(line)
    history = record_line_episode_best_effort(
        line, f"{line}-ep1", is_test=False)
    assert path.is_file()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved == history
    assert saved[-1]["date"] == f"{line}-ep1"
    assert pick1["combo"] in saved[-1]["combos"]
    # 下一集（程序內清單已由寫入清空）避開上一集 combo
    pick2 = _choose(line)
    assert pick2["combo"] != pick1["combo"]
    reset_line_episode(line)


def test_test_output_does_not_record(tmp_path, monkeypatch):
    path = _history_file(tmp_path, monkeypatch, "shorts")
    reset_line_episode("shorts")
    choose_for_line("shorts", SPEC)
    assert record_line_episode_best_effort(
        "shorts", "shorts-test", is_test=True) == []
    assert not path.exists()
    reset_line_episode("shorts")


def test_record_flag_overrides_for_book_subprocess(tmp_path, monkeypatch):
    # 好書正式渲染子程序 TEST_MODE 強制 true，父程序傳
    # RECORD_PRESENTATION_HISTORY=true 仍須寫入；test 傳 false 不寫。
    path = _history_file(tmp_path, monkeypatch, "book")
    reset_line_episode("book")
    choose_for_line("book", SPEC)
    monkeypatch.setenv("RECORD_PRESENTATION_HISTORY", "true")
    history = record_line_episode_best_effort(
        "book", "book-ep1-part-1", is_test=True)
    assert history and path.is_file()
    reset_line_episode("book")
    choose_for_line("book", SPEC)
    monkeypatch.setenv("RECORD_PRESENTATION_HISTORY", "false")
    assert record_line_episode_best_effort(
        "book", "book-ep1-part-2", is_test=False) == []
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert [h["date"] for h in saved] == ["book-ep1-part-1"]
    reset_line_episode("book")


def test_explicit_combos_merged_for_laomo_script_cards(
        tmp_path, monkeypatch):
    # 老莫劇本明寫 technique 不經 choose_for_line，補傳 combos
    # 必須與自動選型一起進歷史。
    path = _history_file(tmp_path, monkeypatch, "laomo")
    reset_line_episode("laomo")
    pick = choose_for_line("laomo", SPEC)
    record_line_episode_best_effort(
        "laomo", "laomo-ep1", combos=["gauge_arc/full"], is_test=False)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert pick["combo"] in saved[-1]["combos"]
    assert "gauge_arc/full" in saved[-1]["combos"]
    reset_line_episode("laomo")


def test_same_key_replaces_different_keys_accumulate(
        tmp_path, monkeypatch):
    # 同集重做（同 key）取代；Shorts 一天多支（不同 key）累積。
    path = _history_file(tmp_path, monkeypatch, "shorts")
    for key in ("shorts-2026-12-18T121000", "shorts-2026-12-18T121000",
                "shorts-2026-12-18T204200"):
        reset_line_episode("shorts")
        choose_for_line("shorts", SPEC)
        record_line_episode_best_effort("shorts", key, is_test=False)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert [h["date"] for h in saved] == [
        "shorts-2026-12-18T121000", "shorts-2026-12-18T204200"]
    reset_line_episode("shorts")


def test_write_failure_is_best_effort(tmp_path, monkeypatch):
    # 歷史路徑不可寫（指向既有目錄）只回 [] 不拋錯、不擋片。
    blocker = tmp_path / "blocked"
    blocker.mkdir()
    monkeypatch.setenv("PRESENTATION_HISTORY_STORY_PATH", str(blocker))
    reset_line_episode("story")
    choose_for_line("story", SPEC)
    assert record_line_episode_best_effort(
        "story", "story-ep1", is_test=False) == []
    reset_line_episode("story")


def test_shorts_info_card_record_helper(tmp_path, monkeypatch):
    path = _history_file(tmp_path, monkeypatch, "shorts")
    reset_line_episode("shorts")
    from media.shorts_info_card import pick_technique, record_info_card_episode
    pick = pick_technique(SPEC)
    history = record_info_card_episode("shorts-independent-1")
    assert history and path.is_file()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert pick["combo"] in saved[-1]["combos"]
    reset_line_episode("shorts")


def test_completion_points_wired_in_source():
    # 每條線的產出完成點都必須真的呼叫寫入（防接線被改掉）。
    expectations = {
        "media/short_renderer.py": 'record_line_episode_best_effort(\n        "shorts"',
        "build_minimal_story.py": "record_line_episode_best_effort(",
        "scripts/build_laomo_segment.py": 'record_line_episode_best_effort(\n        "laomo"',
        "media/tutorial_episode.py": 'record_line_episode_best_effort(\n        "tutorial"',
        "media/shorts_info_card.py": "def record_info_card_episode",
    }
    for rel, needle in expectations.items():
        source = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        assert needle in source, f"{rel} 缺版型歷史寫入接線"
    # 好書子程序：絕對歷史路徑＋正式/test 旗標＋拆集 key
    book = open(os.path.join(ROOT, "scripts/book_deep_dive.py"),
                encoding="utf-8").read()
    for needle in ("PRESENTATION_HISTORY_BOOK_PATH",
                   "RECORD_PRESENTATION_HISTORY",
                   "PRESENTATION_HISTORY_EPISODE_KEY"):
        assert needle in book, f"book_deep_dive 缺 {needle}"
    # workflow 跨 run 保存：好書與老莫都要 persist（prepare 已還原
    # 全套歷史檔，缺 persist 寫入會隨 runner 消失）
    for rel in (".github/workflows/book_deep_dive.yml",
                ".github/workflows/daily_laomo_assemble.yml"):
        wf = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        assert "persist-production-media" in wf, f"{rel} 缺 persist"
    laomo_wf = open(os.path.join(
        ROOT, ".github/workflows/daily_laomo_assemble.yml"),
        encoding="utf-8").read()
    assert "prepare-production-environment" in laomo_wf
