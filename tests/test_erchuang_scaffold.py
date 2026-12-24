import os,sys,tempfile
sys.path.insert(0,os.path.join(os.path.dirname(__file__),"..","scripts"))
from erchuang_scaffold import scaffold
def test_scaffold_ratios_and_guardrails():
    spec={"slug":"t","title":"t","guardrails":["數字標歸屬"],"scenes":[["i01","I","c","k","",("a.mp4","src",[] )],["s01","E","c","k","旁白",("t",["l"],"src","Y","SubCmt","k2")],["s02","E","c","k","旁白",("t",["l"],"src","Y","SubCmt","k2")]]}
    with tempfile.TemporaryDirectory() as td:
        d=scaffold(spec,td);assert os.path.exists(os.path.join(d,"scenes.py"))
    try:
        scaffold({"slug":"x","guardrails":[],"scenes":[]},tempfile.mkdtemp());assert False
    except AssertionError:pass
