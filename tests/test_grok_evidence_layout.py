import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from grok_evidence_layout import FPS, GEOMETRY, SUBTITLE_SAFE_TOP, validate_shot_plan

def good_plan():
    plan = {}
    kinds = [
        dict(kind="evidence", bg="bg1", kicker="真實案例", title="假簡訊",
             panels=[dict(img="sms", crop=(0, 0, 900, 800),
                          boxes=[(10, 10, 200, 90, 0.5)])]),
        dict(kind="host", clip="dual_dog_warn", kicker="不用慌張", headline="先停下來辨別真偽"),
        dict(kind="pip", src="bg2", clip="cat_explain", side="right",
             kicker="定心丸", headline="官方期限還很長"),
        dict(kind="steps", bg="bg3", kicker="第一段", title="四大紅旗", cols=2,
             steps=["看管道|政府不發連結", "看期限|催促必假",
                    "看網址|.gov.tw", "看欄位|要卡號全假"]),
        dict(kind="url_compare", bg="bg4", kicker="真假網址解剖", title="只看斜線前結尾"),
        dict(kind="broll", src="bg5", kicker="紅旗", headline="陌生連結直接關掉"),
    ]
    for i in range(12):
        sh = dict(kinds[i % len(kinds)])
        if "bg" in sh: sh["bg"] = f"{sh['bg']}_{i}"
        if "src" in sh: sh["src"] = f"{sh['src']}_{i}"
        plan[f"b{i:02d}"] = [sh]
    return plan

def test_geometry_locked():
    assert FPS == 30
    assert GEOMETRY["pip"]["window"] == (700, 394)
    assert GEOMETRY["evidence"]["note_chip_y"] + GEOMETRY["evidence"]["note_chip_h"] <= SUBTITLE_SAFE_TOP

def test_good_plan_passes():
    assert validate_shot_plan(good_plan()) == []

def test_reused_broll_blocked():
    p = good_plan(); p["b06"][0]["bg"] = p["b00"][0]["bg"]
    assert any("reused" in e for e in validate_shot_plan(p))

def test_crooked_or_outside_box_blocked():
    p = good_plan(); p["b00"][0]["panels"][0]["boxes"] = [(500, 10, 100, 90, 0.5)]
    assert validate_shot_plan(p)
    p = good_plan(); p["b00"][0]["panels"][0]["boxes"] = [(0, 0, 9999, 90, 0.5)]
    assert any("outside crop" in e for e in validate_shot_plan(p))

def test_static_card_plan_blocked():
    p = {f"b{i:02d}": [dict(kind="broll", src=f"x{i}")] for i in range(12)}
    errs = validate_shot_plan(p)
    assert any("evidence" in e for e in errs) and any("kinds" in e for e in errs)
