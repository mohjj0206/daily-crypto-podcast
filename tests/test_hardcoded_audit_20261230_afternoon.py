"""2026-12-30 下午審計回歸：Shorts 複製上一集骨架＋笑話標記充數。

證據：今日中午 ctkPtSKRcNA 與昨晚 RuWAMR8vQOk visual+sfx 逐幕
序列 14/14 完全相同；s6 [[笑話梗]] 旁白是正經句、梗只在 panel
badge「貓被冤枉還要賠罐罐？」；s13「罐罐先分開放」與昨晚
「罐罐分開放」同梗重複。早上閘門只數標記，充數照樣通過。

修復：標記 beat 旁白須含貓狗/生活梗詞才計數；跨集歷史
assets/shorts_grok_episode_history.json 比對近 3 集，visual+sfx
逐幕相同率皆 >=0.8 或笑話子句相似度 >=0.5 擋在燒 TTS 前；
build 成功 record_episode_history 寫回。
"""
import copy

import pytest

VISUALS = ["paradox_split", "doubt_card", "doubt_card", "paradox_split",
           "etf_bars", "etf_bars", "risks_panel", "alpenglow_speed",
           "alpenglow_speed", "paradox_split", "doubt_card",
           "risks_panel", "risks_panel", "cta_ep02"]
SFX = ["impact", "warn", "warn", "impact", "tick", "tick", "chime",
       "whoosh", "whoosh", "warn", "warn", "warn", "chime", "ding"]
HISTORY = [{"label": "2026-12-29-evening RuWAMR8vQOk", "title": "昨晚",
            "visuals": VISUALS, "sfx": SFX,
            "gag_texts": ["我們還是現貨分批、不開槓桿，"
                          "罐罐分開放才不會一次全沒。"]}]

# 2027-01-02 下午 panel 完整性閘門後，fixture 給完整 panel 形狀
# （缺欄位會畫範本集舊數字，生產集不准空 panel）。
_PANELS = {
    "hook_crash": {"badge_text": "警示", "price_from": 100,
                   "price_to": 60, "drop_pct": 40,
                   "footer_text": "查證來源"},
    "doubt_card": {"heading": "重點", "items": [
        {"tag": "事實", "desc": "查證數字"}]},
    "paradox_split": {
        "left": {"heading": "左", "main": "主", "quote": "引",
                 "metric_text": "指標"},
        "right": {"heading": "右", "main": "主", "quote": "引",
                  "countup_value": 1.5, "countup_suffix": " 億"}},
    "etf_bars": {"badge_text": "資金", "bars": [
        {"label": "甲", "value": 1.0, "bar_fraction": 0.5},
        {"label": "乙", "value": 2.0, "bar_fraction": 0.8}]},
    "alpenglow_speed": {"badge_text": "速度",
        "top": {"label": "上", "value_text": "1 秒",
                "bar_fraction": 0.5},
        "bottom": {"label": "下", "from_value": 10, "to_value": 1,
                   "unit": "秒", "bar_fraction": 0.3},
        "footnote": "註腳"},
    "risks_panel": {"heading": "風險", "items": [
        {"title": "風險一", "sub": "說明"}]},
    "cta_ep02": {"cta_text": "留言訂閱"},
}


def _episode(visuals=None, sfx=None, gag6=None, gag13=None):
    beats = []
    for i in range(14):
        tts = f"你錢包先看第{i + 1}幕查證事實，數字對位面板。"
        beats.append({"id": f"s{i + 1}", "speaker": "cat",
                      "framing": "dual", "emotion": "serious",
                      "visual": (visuals or VISUALS)[i],
                      "sfx": (sfx or SFX)[i],
                      "display": tts, "tts": tts,
                      "panel": copy.deepcopy(
                          _PANELS[(visuals or VISUALS)[i]])})
    beats[5]["tts"] = beats[5]["display"] = gag6 or (
        "官方擔心未來AI模型偽造簽名，誠實的人反而被一起罰。[[笑話梗]]")
    beats[5]["panel"]["badge_text"] = "貓被冤枉還要賠罐罐？"
    beats[12]["tts"] = beats[12]["display"] = gag13 or (
        "後量子簽名明年第一季上路，罐罐先分開放。[[笑話梗]]")
    return {"banner_label": "ETH質押安全深入解讀", "channel_text": "幣圈報報",
            "title": "查證事實數字對位", "beats": beats}


def test_marker_on_straight_narration_panel_gag_not_counted():
    from video_engine_v2.build_shorts_grok import validate_episode
    with pytest.raises(ValueError, match="標記充數"):
        validate_episode(_episode(), production=True, history=[])


def test_identical_visual_sfx_sequence_blocked():
    from video_engine_v2.build_shorts_grok import validate_episode
    ep = _episode(gag6="誠實的人被一起罰，像貓被冤枉還要賠罐罐。[[笑話梗]]",
                  gag13="恢復罰沒前先看公告，骨頭別全埋同一個院子。[[笑話梗]]")
    with pytest.raises(ValueError, match="跨集複製"):
        validate_episode(ep, production=True, history=copy.deepcopy(HISTORY))


def test_reused_gag_clause_blocked_even_if_sequence_differs():
    from video_engine_v2.build_shorts_grok import validate_episode
    visuals = list(reversed(VISUALS))
    ep = _episode(visuals=visuals,
                  gag6="誠實的人被一起罰，像貓被冤枉還要賠罐罐。[[笑話梗]]")
    with pytest.raises(ValueError, match="笑話梗與近集"):
        validate_episode(ep, production=True, history=copy.deepcopy(HISTORY))


def test_fresh_sequence_and_gags_pass_and_record(tmp_path):
    from video_engine_v2.build_shorts_grok import (
        load_shorts_history, record_episode_history, validate_episode)
    visuals = ["hook_crash", "paradox_split", "doubt_card", "etf_bars",
               "risks_panel", "alpenglow_speed", "doubt_card",
               "paradox_split", "risks_panel", "etf_bars",
               "alpenglow_speed", "doubt_card", "risks_panel", "cta_ep02"]
    sfx = ["impact", "tick", "warn", "chime", "whoosh", "ding", "tick",
           "impact", "warn", "chime", "whoosh", "tick", "ding", "ding"]
    ep = _episode(visuals=visuals, sfx=sfx,
                  gag6="誠實的人被一起罰，像貓被冤枉還要賠罐罐。[[笑話梗]]",
                  gag13="恢復罰沒前先看公告，骨頭別全埋同一個院子。[[笑話梗]]")
    out = validate_episode(ep, production=True,
                           history=copy.deepcopy(HISTORY))
    assert len(out["_gag_texts"]) == 2
    path = tmp_path / "hist.json"
    entry = record_episode_history(out, label="test", path=path)
    assert entry["visuals"] == visuals
    assert load_shorts_history(path)[-1]["gag_texts"] == out["_gag_texts"]


def test_nonproduction_not_history_gated():
    from video_engine_v2.build_shorts_grok import validate_episode
    validate_episode(_episode(), history=copy.deepcopy(HISTORY))


def test_internal_joke_labels_on_screen_caught():
    from media.strict_review_gate import internal_label_reasons
    scenes = [{"headline": "冷笑話：我家電表不催繳"},
              {"badge": "鬥嘴"}, {"label": "笑話梗"}]
    assert len(internal_label_reasons(scenes, "anti_scam")) == 3
    # 旁白講冷笑話是內容、不掃 narration 欄位
    assert internal_label_reasons(
        [{"text": "說個冷笑話，我家電表不催繳"}]) == []
