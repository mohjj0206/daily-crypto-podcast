import os,sys,tempfile
sys.path.insert(0,os.path.join(os.path.dirname(__file__),"..","scripts"))
from erchuang_scaffold import scaffold, choose_layout, validate_scenes, SUBTITLE_FONT_FLOOR, SUBTITLE_LAYOUT, validate_subtitle_layout, COMMENT_SUBTITLE, CARD_COLOR_RULE, validate_card_colors
def _spec(scenes=None):
    return {"slug":"t","title":"t","guardrails":["數字標歸屬"],
      "impact":{"benefit":"b","harm":"h","actual_impact":"i","verified_numbers":"n","causality_proven":False},
      "interview_seconds":360,"total_seconds":600,
      "scenes":scenes or [
        ["op","E","開場說明","k","你手上的比特幣被說成龐氏，塞勒直接回擊",("t",["l"],"src","Y","SubCmt","k2")],
        ["i01","I","訪談","k","",("a.mp4","src",[(0,10,"第一句"),(10,20,"第二句")],"評論")],
        ["i02","I","訪談","k","",("b.mp4","src",[(0,10,"第一句")],"評論")],
        ["i03","I","訪談","k","",("c.mp4","src",[(0,10,"第一句")],"評論")],
        ["cl","E","結尾","k","結尾旁白訂閱",("t",["l"],"src","Y","SubCmt","k2")]]}
def test_scaffold_ok():
    with tempfile.TemporaryDirectory() as td:
        d=scaffold(_spec(),td);assert os.path.exists(os.path.join(d,"scenes.py"))
def test_opening_closing_required():
    for bad in (_spec()["scenes"][1:], _spec()["scenes"][:-1]):
        try: scaffold(_spec(bad),tempfile.mkdtemp());assert False
        except AssertionError:pass
def test_interview_translation_completeness():
    scenes=_spec()["scenes"]; scenes[1]=["i01","I","訪談","k","",("a.mp4","src",[(0,5,"一句"),(15,20,"漏了中間")],"評論")]
    try: validate_scenes(scenes);assert False
    except AssertionError:pass
def test_subtitle_font_floor():
    spec=_spec(); spec["subtitle_fonts"]={"SubOrig":42,"SubCmt":40}
    try: scaffold(spec,tempfile.mkdtemp());assert False
    except AssertionError:pass
    assert SUBTITLE_FONT_FLOOR["SubOrig"]>=58 and SUBTITLE_FONT_FLOOR["SubCmt"]>=64
def test_choose_layout_no_consecutive_repeat():
    assert choose_layout(["i","I","c","k",""])=="A"
    assert choose_layout(["s","E","c","數字","漲了10億美元"])=="C"
    assert choose_layout(["s","E","c","數字","漲了10億美元"],prev="C")=="B"
    assert choose_layout(["s","E","c","觀點","我認為"])=="B"

def test_subtitle_full_width_centered():
    # Mo 2026-12-25 08:22: 全寬置中, 不得中左窄框 (舊 MarginR=360)
    assert validate_subtitle_layout()
    assert SUBTITLE_LAYOUT["margin_l"] == SUBTITLE_LAYOUT["margin_r"] == 48
    assert SUBTITLE_LAYOUT["alignment"] == 2
    bad = dict(SUBTITLE_LAYOUT, margin_r=360)
    try: validate_subtitle_layout(bad); assert False
    except AssertionError: pass
    spec = _spec(); spec["subtitle_layout"] = bad
    try: scaffold(spec, tempfile.mkdtemp()); assert False
    except AssertionError: pass

def test_comment_subtitle_and_card_colors():
    assert COMMENT_SUBTITLE["font_floor"] >= 64 and COMMENT_SUBTITLE["layer"] == "top_after_overlay"
    assert CARD_COLOR_RULE["yellow_reserved_for"] == "SubCmt"
    for c in CARD_COLOR_RULE["title_palette"]: assert validate_card_colors(c)
    for bad in ("yellow", "white"):
        try: validate_card_colors(bad); assert False
        except AssertionError: pass
