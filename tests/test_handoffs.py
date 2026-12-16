"""段落交接回歸測試（Mo 2026-12-16 15:50）。"""
from media.handoffs import (
    check_no_premature_farewell, pick_catdog_takeback,
    pick_laomo_handoff_back, pick_laomo_opening, pick_laomo_toss,
    pick_resume_line)
from media.branding import OPENING_ORDER, opening_plan
from scripts.narration_rules import HANDOFF_RULE


def test_resume_line_topic_and_rotation():
    role, text = pick_resume_line("2026-12-16|title", topic="比特幣")
    assert "比特幣" in text and role in ("男", "女")
    lines = {pick_resume_line(f"day{i}", topic="比特幣")[1]
             for i in range(30)}
    assert len(lines) >= 4  # 跨集輪替不罐頭
    # 同集重跑同句
    assert pick_resume_line("s", topic="比特幣") == \
        pick_resume_line("s", topic="比特幣")


def test_resume_avoids_previous_speaker():
    for i in range(30):
        role, _ = pick_resume_line(f"seed{i}", topic="比特幣",
                                   avoid_role="男")
        assert role == "女"


def test_laomo_handoffs_no_farewell():
    for i in range(30):
        assert check_no_premature_farewell(
            pick_laomo_handoff_back(f"s{i}"))["ok"]
        assert check_no_premature_farewell(
            pick_laomo_opening(f"s{i}"))["ok"]
        assert "老莫" in pick_laomo_toss(f"s{i}")[1]
        assert pick_catdog_takeback(f"s{i}")[1]


def test_premature_farewell_blocked():
    assert not check_no_premature_farewell("我是老莫，我們下次見。")["ok"]
    assert check_no_premature_farewell(
        "我是老莫，我們下次見。", is_final_segment=True)["ok"]


def test_opening_plan_includes_resume():
    assert OPENING_ORDER == ("hook", "key_point", "transition",
                             "brand_intro", "resume", "briefing")
    plan = opening_plan([6.0, 6.0, 30.0], transition_seconds=3.0,
                        resume_seconds=2.5)
    assert plan["resume_seconds"] == 2.5
    assert plan["briefing_start_seconds"] == \
        plan["resume_start_seconds"] + 2.5


def test_handoff_rule_written():
    assert "下次見" in HANDOFF_RULE and "交棒" in HANDOFF_RULE


def test_laomo_trigger():
    from media.handoffs import should_include_laomo
    assert should_include_laomo({"btc_24h_pct": -6.2})[0]
    assert should_include_laomo({"fear_greed": 5})[0]
    assert should_include_laomo({"etf_flow_usd": -530_000_000})[0]
    assert should_include_laomo({}, controversy=True)[0]
    assert not should_include_laomo(
        {"btc_24h_pct": 1.2, "fear_greed": 45})[0]


def test_resume_fade_lead_before_voice_and_subtitle():
    """Mo 2026-12-16 16:13：淡入未完就卡字幕不合格。

    接話段前置 RESUME_FADE_LEAD_SECONDS 靜音淡入，淡入完成才
    出聲＋字幕；renderer 音訊/字幕/畫面共用 resume_total 單一
    時間軸，字幕不重疊（validate_caption_timeline 已擋重疊）。
    """
    from media.branding import RESUME_FADE_LEAD_SECONDS
    assert RESUME_FADE_LEAD_SECONDS >= 0.6
    src = open("media/scene_engine/renderer.py", encoding="utf-8").read()
    assert "opening_resume_lead.mp3" in src
    assert "timeline.advance(resume_lead)" in src
    assert "resume_total = resume_lead + resume_dur" in src
    # 畫面/偏移一律 resume_total，不再用 resume_dur 當段長
    assert "trans_dur + intro_dur + resume_dur" not in src
    branding = open("media/branding.py", encoding="utf-8").read()
    assert "fade = min(RESUME_FADE_LEAD_SECONDS, duration)" in branding
