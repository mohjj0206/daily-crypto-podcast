"""2026-12-29 下午審計回歸：舊集分支載體落後 main 245 commit，
字幕逐字覆蓋閘門不在分支上，今日中午 Shorts fadt9mQvYfQ
display 逐幕覆蓋 0.22-0.55 仍公開。

修復：production episode 驗證擋重點句字幕（燒 TTS 前）＋
build/upload 生產載體新鮮度閘門（落後 main 擋公開）。
"""
import copy

import pytest

# 今日中午 Shorts 真實形狀（s1/s3，episode.json 原文）
TODAY_BEATS = [
    {"id": "s1", "speaker": "cat", "framing": "dual", "emotion": "roast",
     "visual": "paradox_split",
     "panel": {"left": {"heading": "壞帳", "main": "自己賠",
                        "quote": "治理通過", "metric_text": "39,639 ETH"},
               "right": {"heading": "金庫", "main": "補洞",
                         "quote": "約6,300萬", "countup_value": 6300,
                         "countup_suffix": " 萬美元"}},
     "display": "借貸協議自己賠壞帳？\n39,639顆ETH、約6,300萬美元",
     "tts": "借貸協議要自己賠壞帳了！Aave通過拿出三萬九千六百三十九顆"
            "以太幣，約六千三百萬美元，補以太坊市場的洞。"},
    {"id": "s3", "speaker": "cat", "framing": "dual", "emotion": "roast",
     "visual": "etf_bars",
     "panel": {"badge_text": "金庫變化", "bars": [
         {"label": "賠付前", "value": 9400, "bar_fraction": 0.94},
         {"label": "賠付後", "value": 3100, "bar_fraction": 0.31}]},
     "display": "金庫從約九千四百萬剩約三千一百萬\n貓的罐罐預算直接少一大截",
     "tts": "這一賠，金庫從約九千四百萬美元剩約三千一百萬，其中約"
            "二千五百萬是穩定幣；貓的罐罐預算直接少一大截。"},
]


def _episode(beats):
    return {"banner_label": "DeFi壞帳深入解讀", "channel_text": "幣圈報報",
            "title": "Aave自己賠6,300萬美元？", "beats": copy.deepcopy(beats)}


def test_production_validate_blocks_summary_display_today_shape():
    from video_engine_v2.build_shorts_grok import validate_episode
    with pytest.raises(ValueError, match="逐字覆蓋"):
        validate_episode(_episode(TODAY_BEATS), production=True)


def test_nonproduction_validate_keeps_example_compatible():
    from video_engine_v2.build_shorts_grok import validate_episode
    ep = validate_episode(_episode(TODAY_BEATS))
    assert len(ep["beats"]) == 2


def test_production_validate_passes_verbatim_display():
    from video_engine_v2.build_shorts_grok import validate_episode
    beats = copy.deepcopy(TODAY_BEATS)
    for beat in beats:
        beat["display"] = beat["tts"]
    ep = validate_episode(_episode(beats), production=True)
    assert len(ep["beats"]) == 2


def test_freshness_reasons_behind_245_blocked():
    from media.production_freshness import freshness_reasons
    reasons = freshness_reasons({"behind_by": 245, "ahead_by": 53})
    assert len(reasons) == 1 and "245" in reasons[0]


def test_freshness_reasons_merged_main_passes():
    from media.production_freshness import freshness_reasons
    assert freshness_reasons({"behind_by": 0, "ahead_by": 53}) == []
    assert freshness_reasons({"status": "identical",
                              "behind_by": 0, "ahead_by": 0}) == []


def test_freshness_missing_or_failed_compare_fail_closed():
    from media.production_freshness import (
        freshness_reasons, head_freshness_reasons)
    assert freshness_reasons({})
    assert freshness_reasons(None)

    def boom(repo, sha):
        raise OSError("network down")

    reasons, checked = head_freshness_reasons("abc123", fetch=boom)
    assert checked and reasons


def test_freshness_local_no_sha_not_blocked(monkeypatch):
    from media.production_freshness import head_freshness_reasons
    monkeypatch.delenv("GITHUB_SHA", raising=False)
    reasons, checked = head_freshness_reasons("")
    assert reasons == [] and checked is False


def test_production_wiring_present():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    builder = (root / "video_engine_v2/build_shorts_grok.py").read_text(
        encoding="utf-8")
    assert "load_episode(args.episode, production=True)" in builder
    assert "head_freshness_reasons" in builder
    upload = (root / "scripts/upload_shorts_file.py").read_text(
        encoding="utf-8")
    assert "_freshness_gate_check(privacy_status)" in upload
    main_body = upload[upload.index("def main():"):]
    assert main_body.index("_freshness_gate_check(privacy_status)") < \
        main_body.index("_subtitle_gate_check(privacy_status)")
