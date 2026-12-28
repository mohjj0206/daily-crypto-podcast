"""防詐騙分鏡/ASS字幕：GROK 首集（f0b3be2）做法程式化回歸測試。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from anti_scam_shotplan import (  # noqa: E402
    B, EV, H, P, ST, build_ass, split_lines, validate_ass, validate_shot_plan,
)

BEATS = [
    {"id": "b01", "chapter": "cold_open", "speaker": "cat", "emotion": "shocked", "tts": "收到盜刷通知。"},
    {"id": "b02", "chapter": "part1", "speaker": "dog", "emotion": "warn", "tts": "看寄件人。"},
    {"id": "b03", "chapter": "part2", "speaker": "cat", "emotion": "explain", "tts": "截圖解析。"},
    {"id": "b04", "chapter": "part3", "speaker": "dog", "emotion": "explain", "tts": "自行查證。"},
]


def good_plan():
    return {
        "b01": [EV("bg_phone", [dict(img="shot1", crop=(48, 300, 980, 980), caption="寄件人",
                                     boxes=[(210, 330, 900, 455, 0.5, "陌生寄件人"),
                                            (70, 490, 860, 900, 1.3, "恐嚇期限")])],
                   kicker="真實截圖", title="盜刷？")],
        "b02": [P("bg_texting", "cat_explain", "紅旗一", "看寄件人")],
        "b03": [ST("bg_hacker", "第二段", "詐騙鏈條", ["收到訊息", "恐慌", "加假客服"], cols=2)],
        "b04": [B("bg_app", "查證", "自己打開官方 App")],
    }


def test_good_plan_passes():
    assert validate_shot_plan(good_plan(), BEATS) == []


def test_missing_and_unknown_beat_blocked():
    plan = good_plan(); del plan["b04"]; plan["b99"] = [H("cat_explain")]
    errs = validate_shot_plan(plan, BEATS)
    assert any("b04" in e for e in errs) and any("b99" in e for e in errs)


def test_material_reuse_blocked():
    plan = good_plan(); plan["b04"] = [B("bg_phone")]
    assert any("重複" in e for e in validate_shot_plan(plan, BEATS))


def test_evidence_box_delay_must_increase():
    plan = good_plan()
    plan["b01"][0]["panels"][0]["boxes"] = [(0, 0, 10, 10, 1.3, "a"), (0, 0, 10, 10, 0.5, "b")]
    assert any("delay" in e for e in validate_shot_plan(plan, BEATS))


def test_host_only_ratio_blocked():
    plan = {b["id"]: [H("cat_explain")] for b in BEATS}
    assert any("host-only" in e for e in validate_shot_plan(plan, BEATS))


def test_split_lines_short_phrases():
    lines = split_lines("手機突然跳出一則 iMessage：蝦皮購物支援中心通知您，帳戶出現疑似盜刷，合計十萬五千元。")
    assert lines and all(len(x) <= 24 for x in lines)
    assert "".join(lines).replace(" ", "") == "手機突然跳出一則iMessage：蝦皮購物支援中心通知您，帳戶出現疑似盜刷，合計十萬五千元。"


def test_build_and_validate_ass_main_and_shorts():
    events = [(0.0, 2.27, "手機突然跳出一則 iMessage："), (2.28, 4.63, "蝦皮購物支援中心通知您，")]
    assert validate_ass(build_ass(events, "main"), "main") == []
    assert validate_ass(build_ass(events, "shorts"), "shorts") == []
    # 邊距改掉（遮擋風險）須擋
    bad = build_ass(events, "shorts").replace(",60,150,420,", ",60,60,48,")
    assert validate_ass(bad, "shorts")


def test_ass_overlap_and_verbatim_blocked():
    events = [(0.0, 3.0, "第一句。"), (2.0, 4.0, "第二句。")]
    assert any("重疊" in e for e in validate_ass(build_ass(events), "main"))
    ok = [(0.0, 2.0, "收到詐騙不用慌張，"), (2.0, 4.0, "先停下來辨別真偽。")]
    assert validate_ass(build_ass(ok), "main", "收到詐騙不用慌張，先停下來辨別真偽。") == []
    assert validate_ass(build_ass(ok), "main", "完全不同的旁白。")


def test_grok_ep01_copied_files_validate():
    """copy 回來的 GROK 首集 script/shot_plan/ASS 本身須通過新閘門。"""
    ep = ROOT / "video_engine_v2/episodes/anti_scam_ep01"
    if not ep.exists():
        return
    script = json.loads((ep / "script.json").read_text("utf-8"))
    ns = {}
    exec((ep / "shot_plan.py").read_text("utf-8"), ns)  # noqa: S102 - repo 內已審查分鏡檔
    assert validate_shot_plan(ns["PLAN"], script["beats"]) == []
    main_ass = (ep / "anti_scam_01_main.ass").read_text("utf-8")
    shorts_ass = (ep / "anti_scam_01_shorts.ass").read_text("utf-8")
    assert validate_ass(main_ass, "main") == []
    assert validate_ass(shorts_ass, "shorts") == []
