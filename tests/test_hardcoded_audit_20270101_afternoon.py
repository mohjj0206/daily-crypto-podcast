"""2027-01-01 下午審計：Shorts 歷史去重身分錯誤＋面板洗版＋freshness token。

證據：label 是輸出目錄名、生產載體目錄跨集重用，舊 merge 以 label
判同集——12-31 晚 AETS9Maj0tg 與中午同 label 被 already-recorded
吞掉（main 歷史無該集）；今日中午 a7PBbbUgUk0 歷史是舊草稿序列、
final 版寫不進去。AETS doubt_card 6/12=50% 集內洗版無閘門。
freshness compare 未帶 token，今午上傳被 rate limit 誤擋多次。
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from video_engine_v2.build_shorts_grok import (  # noqa: E402
    merge_history_entry, visual_share_reasons)

_QQ72 = {"label": "facestealer-2026-12-26-evening",
         "title": "開空單被抬走？BTC衝51,629，空單爆3.5億",
         "visuals": ["paradox_split", "doubt_card"], "sfx": ["impact"],
         "gag_texts": ["像貓撲雷射筆"]}
_AETS = {"label": "facestealer-2026-12-26-evening",
         "title": "你的交易紀錄被看光？資金沒事，釣魚才要命",
         "visuals": ["doubt_card", "doubt_card"], "sfx": ["impact"],
         "gag_texts": ["罐頭藏哪被狗知道"]}


def test_same_label_different_episode_not_swallowed():
    # AETS 形狀：同 label 不同標題 = 不同集，必須新增（舊邏輯吞掉）。
    merged = merge_history_entry([_QQ72], _AETS)
    assert len(merged) == 2 and merged[-1]["title"] == _AETS["title"]


def test_same_title_draft_replaced_by_final():
    # 今午形狀：同標題、草稿序列 vs final 序列，原位更新不新增。
    draft = {"label": "bither-2027-01-01-noon", "title": "錢包今天停運",
             "visuals": ["doubt_card"] * 5, "sfx": ["warn"],
             "gag_texts": ["免費門神只能退休"]}
    final = {"label": "bither-2027-01-01-noon", "title": "錢包今天停運",
              "visuals": ["paradox_split"] * 4, "sfx": ["whoosh"],
              "gag_texts": ["比特汪都想幫牠打卡下班"]}
    merged = merge_history_entry([_QQ72, draft], final)
    assert len(merged) == 2 and merged[1] == final


def test_exact_rerun_still_dedupes():
    assert merge_history_entry([_QQ72], dict(_QQ72)) == [_QQ72]


def test_visual_share_blocks_aets_shape_passes_today():
    aets = [{"visual": v} for v in (
        ["doubt_card"] * 6 + ["paradox_split"] * 2
        + ["risks_panel"] * 2 + ["alpenglow_speed", "cta_ep02"])]
    reasons = visual_share_reasons(aets)
    assert len(reasons) == 1 and "doubt_card" in reasons[0]
    today = [{"visual": v} for v in (
        ["paradox_split"] * 4 + ["doubt_card"] * 3
        + ["risks_panel"] * 2 + ["etf_bars", "alpenglow_speed",
                                 "cta_ep02"])]
    assert visual_share_reasons(today) == []
    assert visual_share_reasons(aets[:6]) == []  # 短集不套


def test_history_file_has_aets_and_final_bither():
    hist = json.loads((Path(__file__).resolve().parents[1]
                       / "assets" / "shorts_grok_episode_history.json")
                      .read_text(encoding="utf-8"))
    labels = [e["label"] for e in hist]
    assert any("AETS9Maj0tg" in x for x in labels)
    bither = [e for e in hist if "a7PBbbUgUk0" in e["label"]][0]
    assert bither["visuals"].count("paradox_split") == 4
    assert bither["visuals"].count("doubt_card") == 3
    assert any("打卡下班" in g for g in bither["gag_texts"])


def test_freshness_compare_sends_token(monkeypatch):
    import media.production_freshness as pf
    seen = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"behind_by": 0}'

    def _fake_urlopen(req, timeout=0):
        seen["auth"] = req.get_header("Authorization")
        return _Resp()

    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setattr(pf.urllib.request, "urlopen", _fake_urlopen)
    assert pf._fetch_compare("o/r", "abc") == {"behind_by": 0}
    assert seen["auth"] == "Bearer test-token"
    monkeypatch.delenv("GITHUB_TOKEN")
    monkeypatch.delenv("GH_TOKEN", raising=False)
    pf._fetch_compare("o/r", "abc")
    assert seen["auth"] is None
    assert os.environ.get("GITHUB_TOKEN") is None
