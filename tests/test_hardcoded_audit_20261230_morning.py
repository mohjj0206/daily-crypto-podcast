"""2026-12-30 早上審計回歸：獨立 Shorts 笑話梗無程式閘門。

證據：2026-12-29 中午 fadt9mQvYfQ 旁白明確笑話梗 1 處、晚間
RuWAMR8vQOk 旁白明確笑話梗 1 處（s13「罐罐分開放」；s6 僅 panel
badge「錢跑得比貓追罐罐還快」不算旁白梗），shorts-log 兩支皆記
2 處。validate_episode production 只查字幕逐字覆蓋、不查笑話。

修復：production 且 >=6 beats 須至少 2 個不同 beat 帶 [[笑話梗]]
標記，計數後剝除不進字幕/TTS；panel 帶標記擋下（內部術語不上
畫面）；範例集非生產不套門檻。
"""
import copy

import pytest


_VISUALS = ["paradox_split", "doubt_card", "etf_bars", "risks_panel",
            "alpenglow_speed"]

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


def _beat(i, tts, display=None, panel=None):
    # 2027-01-01 下午面板分布閘門（單一 visual >40% 擋）後，
    # fixture 依幕號輪替面板，不再全集 doubt_card 洗版。
    return {"id": f"s{i}", "speaker": "cat", "framing": "dual",
            "emotion": "serious", "visual": _VISUALS[i % len(_VISUALS)],
            "display": display if display is not None else tts,
            "tts": tts,
            "panel": {**copy.deepcopy(
                _PANELS[_VISUALS[i % len(_VISUALS)]]),
                **(panel or {})}}


def _episode(beats):
    return {"banner_label": "交易所安全深入解讀", "channel_text": "幣圈報報",
            "title": "假入金捲走真錢", "beats": copy.deepcopy(beats)}


# 昨晚 RuWAMR8vQOk 真實形狀濃縮：旁白梗僅 s13 一處、s6 梗只在 badge
YESTERDAY_EVENING = [
    _beat(1, "四十點九萬美元重複用，估計捲走約八千七百六十萬美元！"),
    _beat(2, "Coinbase聖誕節假入金攻擊，BitOK十二月二十八日公布調查。"),
    _beat(3, "Solana上的USDC送進入金地址，幾乎同時把同一筆拿回去。"),
    _beat(4, "系統卻還記成入金成功，攻擊者再提領真錢、一直重複。"),
    _beat(5, "至少二百二十七筆假入金被入帳，主攻擊約六十六分鐘。"),
    _beat(6, "約百分之九十八的估計損失，三十五分鐘內就離開了。",
          panel={"badge_text": "錢跑得比貓追罐罐還快"}),
    _beat(7, "準備約十九個月，從二零二五年五月就開始小額測試。"),
    _beat(8, "別把全部身家放一處，也別信要你轉去安全錢包的訊息。"),
    _beat(9, "我們還是現貨分批、不開槓桿，罐罐分開放才不會一次全沒。"),
    _beat(10, "你的幣還全放交易所嗎？留言點題，訂閱跟上，明天中午見！"),
]


def test_production_blocks_one_gag_yesterday_shape():
    from video_engine_v2.build_shorts_grok import validate_episode
    beats = copy.deepcopy(YESTERDAY_EVENING)
    beats[8]["tts"] += "[[笑話梗]]"
    beats[8]["display"] += "[[笑話梗]]"
    with pytest.raises(ValueError, match="笑話梗不足"):
        validate_episode(_episode(beats), production=True)


def test_production_blocks_zero_gag_unmarked():
    from video_engine_v2.build_shorts_grok import validate_episode
    with pytest.raises(ValueError, match="笑話梗不足"):
        validate_episode(_episode(YESTERDAY_EVENING), production=True)


def test_production_passes_two_gags_and_strips_markers():
    from video_engine_v2.build_shorts_grok import validate_episode
    beats = copy.deepcopy(YESTERDAY_EVENING)
    # 下午審計後標記須旁白含梗詞：beat4 改真笑話句（原正經句掛標記充數）
    beats[3]["tts"] = "系統記成入金成功，像貓把魚乾叼走還回頭看你。[[笑話梗]]"
    beats[3]["display"] = beats[3]["tts"]
    beats[8]["tts"] = "別把全部身家放一處，骨頭別全埋同一個院子。[[笑話梗]]"
    beats[8]["display"] = beats[8]["tts"]
    ep = validate_episode(_episode(beats), production=True)
    for beat in ep["beats"]:
        assert "[[笑話梗]]" not in beat["tts"]
        assert "[[笑話梗]]" not in beat["display"]


def test_two_markers_same_beat_do_not_count_twice():
    from video_engine_v2.build_shorts_grok import validate_episode
    beats = copy.deepcopy(YESTERDAY_EVENING)
    beats[8]["tts"] += "[[笑話梗]][[笑話梗]]"
    with pytest.raises(ValueError, match="笑話梗不足"):
        validate_episode(_episode(beats), production=True)


def test_panel_marker_blocked_internal_term_on_screen():
    from video_engine_v2.build_shorts_grok import validate_episode
    beats = copy.deepcopy(YESTERDAY_EVENING)
    beats[5]["panel"] = {"badge_text": "錢跑得比貓追罐罐還快[[笑話梗]]"}
    with pytest.raises(ValueError, match="內部製作術語"):
        validate_episode(_episode(beats), production=True)


def test_nonproduction_example_not_gated_but_stripped():
    from video_engine_v2.build_shorts_grok import validate_episode
    beats = copy.deepcopy(YESTERDAY_EVENING)
    beats[8]["tts"] += "[[笑話梗]]"
    ep = validate_episode(_episode(beats))
    assert "[[笑話梗]]" not in ep["beats"][8]["tts"]


def test_unknown_sfx_kind_blocked_not_silent_tick():
    from video_engine_v2.build_shorts_grok import validate_episode
    beats = copy.deepcopy(YESTERDAY_EVENING)
    beats[0]["sfx"] = "explosion"
    with pytest.raises(ValueError, match="sfx 未知 kind"):
        validate_episode(_episode(beats))
    beats[0]["sfx"] = "warn"
    validate_episode(_episode(beats))
