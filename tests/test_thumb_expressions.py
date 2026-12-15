"""縮圖表情選擇測試（Mo 2026-12-15）：情緒對照＋輪替避連續重複。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from media.thumb_expressions import (  # noqa: E402
    EXPRESSIONS, choose_expression, emotion_for_text, expression_path,
    load_history, record_history,
)

BASE = os.path.join(os.path.dirname(__file__), "..", "assets",
                    "thumb_expressions")


def test_emotion_mapping():
    assert emotion_for_text("比特幣失守4萬5！恐懼指數只剩5")[0] == "shocked"
    assert emotion_for_text("硬體錢包也出事？十一萬客戶住址外洩")[0] == "warn"
    assert emotion_for_text("比特幣一個月後，六萬還是兩萬六？")[0] == "thinking"
    assert emotion_for_text("以太坊升級啟動，價格卻跌破一千四")[0] == "shocked"
    assert emotion_for_text("以太坊升級啟動")[0] == "curious"
    assert emotion_for_text("比特幣突破新高")[0] == "happy"
    assert emotion_for_text("今天市場整理")[0] == "default"


def test_warn_beats_shocked():
    # 安全主題優先於跌幅詞彙。
    assert emotion_for_text("外洩後價格大跌")[0] == "warn"


def test_rotation_avoids_recent():
    hist = [{"date": "2026-12-14", "expression": "shocked"}]
    got = choose_expression("比特幣失守4萬5", hist, base_dir=BASE)
    assert got["expression"] != "shocked"
    assert got["expression"] in ("serious", "thinking")


def test_no_consecutive_repeat_same_emotion():
    hist = []
    picks = []
    for day in range(3):
        got = choose_expression("比特幣大跌爆倉", hist, base_dir=BASE)
        picks.append(got["expression"])
        hist.append({"date": f"2026-12-{13 + day}",
                     "expression": got["expression"]})
    assert len(set(picks)) == 3, picks


def test_all_expression_assets_exist():
    for name in EXPRESSIONS:
        assert os.path.isfile(expression_path(name, BASE)), name


def test_missing_assets_fallback_none(tmp_path):
    got = choose_expression("比特幣大跌", [], base_dir=str(tmp_path))
    assert got["expression"] is None and got["path"] is None


def test_history_roundtrip(tmp_path):
    path = str(tmp_path / "hist.json")
    record_history(path, "2026-12-15", "shocked")
    record_history(path, "2026-12-15", "warn")  # 同日覆寫
    hist = load_history(path)
    assert hist == [{"date": "2026-12-15", "expression": "warn"}]
