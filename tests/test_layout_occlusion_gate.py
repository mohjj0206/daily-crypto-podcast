import sys; sys.path.insert(0, ".")
from scripts.layout_occlusion_gate import layout_occlusion_reasons, declare_layout
GOOD={"width":1920,"height":1080,"scenes":[{"scene":1,"kind":"broll","material_rect":[0,0,1920,1080],"card_rect":[1382,64,460,172]}]}
def test_good_passes(): assert layout_occlusion_reasons(GOOD)==[]
def test_covered_broll_blocked():
    bad={"width":1920,"height":1080,"scenes":[{"scene":1,"material_rect":[0,0,1920,1080],"card_rect":[200,150,1520,700]}]}
    assert layout_occlusion_reasons(bad)
def test_non_fullframe_blocked():
    bad={"width":1920,"height":1080,"scenes":[{"scene":1,"material_rect":[100,100,800,450]}]}
    assert layout_occlusion_reasons(bad)
def test_subtitle_zone_blocked():
    bad={"width":1920,"height":1080,"scenes":[{"scene":1,"material_rect":[0,0,1920,1080],"card_rect":[1382,900,460,150]}]}
    assert layout_occlusion_reasons(bad)
if __name__=="__main__":
    for f in [test_good_passes,test_covered_broll_blocked,test_non_fullframe_blocked,test_subtitle_zone_blocked]: f()
    print("ok")
