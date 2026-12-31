"""2026-12-31 早上審計：Shorts 歷史寫回 main 斷線。
昨晚 f9_cgdwNomY build 成功只寫 runner 本機檔，main 歷史仍 2 筆，
下一集複製昨晚 visual/sfx 序列也擋不到。修：merge 去重 +
builder 用 GITHUB_TOKEN Contents API 寫回 main，失敗 build 紅燈。
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from video_engine_v2.build_shorts_grok import (  # noqa: E402
    commit_history_entry_to_github, episode_history_reasons,
    merge_history_entry)

EVENING = {
    "label": "2026-12-30-evening f9_cgdwNomY",
    "title": "交易所被駭後你還入金？660萬美元六成是後來被偷",
    "visuals": ["paradox_split", "doubt_card", "etf_bars", "paradox_split",
                "etf_bars", "doubt_card", "risks_panel", "alpenglow_speed",
                "paradox_split", "doubt_card", "risks_panel", "doubt_card",
                "doubt_card", "cta_ep02"],
    "sfx": ["impact", "warn", "impact", "warn", "tick", "warn", "chime",
            "whoosh", "warn", "warn", "warn", "chime", "impact", "ding"],
    "gag_texts": ["收銀台沒人顧，貓都想報警。",
                  "罐罐別全放同一個收銀台。"],
}


def test_merge_appends_and_dedupes():
    hist = merge_history_entry([], EVENING)
    assert len(hist) == 1
    assert len(merge_history_entry(hist, EVENING)) == 1  # 同 label 去重
    same_seq = dict(EVENING, label="other")
    assert len(merge_history_entry(hist, same_seq)) == 1  # 同序列去重


def test_evening_entry_blocks_copycat_next_episode():
    beats = [{"visual": v, "sfx": s}
             for v, s in zip(EVENING["visuals"], EVENING["sfx"])]
    reasons = episode_history_reasons(beats, ["全新梗，狗想下班。"], [EVENING])
    assert reasons and "f9_cgdwNomY" in reasons[0]


def test_history_file_contains_evening():
    p = (Path(__file__).resolve().parents[1] / "assets"
         / "shorts_grok_episode_history.json")
    hist = json.loads(p.read_text(encoding="utf-8"))
    assert any(h["label"] == EVENING["label"] for h in hist)
    assert len(hist) >= 3


def test_writeback_skipped_without_token(monkeypatch=None):
    old = {k: os.environ.pop(k, None)
           for k in ("GITHUB_TOKEN", "GITHUB_REPOSITORY")}
    try:
        assert commit_history_entry_to_github(EVENING) == "skipped:no-token"
    finally:
        for k, v in old.items():
            if v is not None:
                os.environ[k] = v
