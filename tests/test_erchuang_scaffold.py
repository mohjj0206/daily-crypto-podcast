import os,sys,tempfile
sys.path.insert(0,os.path.join(os.path.dirname(__file__),"..","scripts"))
from erchuang_scaffold import scaffold
def test_scaffold_ratios_and_guardrails():
    spec={"slug":"t","title":"t","guardrails":["數字標歸屬"],"impact":{"benefit":"b","harm":"h","actual_impact":"i","verified_numbers":"n","causality_proven":False},"scenes":[["i01","I","c","k","",("a.mp4","src",[] )],["s01","E","c","k","旁白",("t",["l"],"src","Y","SubCmt","k2")],["s02","E","c","k","旁白",("t",["l"],"src","Y","SubCmt","k2")]]}
    with tempfile.TemporaryDirectory() as td:
        d=scaffold(spec,td);assert os.path.exists(os.path.join(d,"scenes.py"))
    try:
        scaffold({"slug":"x","guardrails":[],"scenes":[]},tempfile.mkdtemp());assert False
    except AssertionError:pass
def test_choose_layout_no_consecutive_repeat():
    from erchuang_scaffold import choose_layout
    assert choose_layout(["i","I","c","k",""])=="A"
    assert choose_layout(["s","E","c","數字","漲了10億美元"])=="C"
    assert choose_layout(["s","E","c","數字","漲了10億美元"],prev="C")=="B"
    assert choose_layout(["s","E","c","觀點","我認為"])=="B"
