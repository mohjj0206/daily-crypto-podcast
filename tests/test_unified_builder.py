import sys; sys.path.insert(0, ".")
from video_engine_v2.unified_builder import validate_episode, select_beats
EP={"width":1920,"height":1080,"beats":[{"narration":"a","keyword":"k","asset":"x.mp4"}]*5,"sample_beats":2}
def test_sample_formal_same_validation():
    validate_episode(EP)
    assert len(select_beats(EP,"sample"))==2 and len(select_beats(EP,"formal"))==5
def test_bad_layout_blocked():
    ep=dict(EP); ep["layout_evidence"]={"width":1920,"height":1080,"scenes":[{"scene":1,"material_rect":[0,0,960,540]}]}
    try:
        validate_episode(ep); assert False
    except ValueError: pass
if __name__=="__main__":
    test_sample_formal_same_validation(); test_bad_layout_blocked(); print("ok")
