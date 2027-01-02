import sys; sys.path.insert(0, ".")
from scripts.narration_rules import find_internal_terms_in_episode, assert_no_internal_terms
from video_engine_v2.unified_builder import validate_episode
# 2027-01-02 KN77kHsVOvo: marker in beats[].tts, narration clean -> must block
EP={"width":1080,"height":1920,"beats":[{"narration":"肉乾三十五包都沒這麼誇張。","tts":"肉乾三十五包都沒這麼誇張。[[笑話梗]]","asset":"x.jpg"}]}
def test_tts_marker_blocked():
    hits=find_internal_terms_in_episode(EP)
    assert any(h[0]=="beats[0].tts" for h in hits), hits
    for fn in (lambda: assert_no_internal_terms(EP), lambda: validate_episode(EP)):
        try:
            fn(); assert False, "not blocked"
        except ValueError: pass
def test_clean_passes():
    ep={"width":1080,"height":1920,"beats":[{"narration":"肉乾三十五包都沒這麼誇張。","tts":"肉乾三十五包都沒這麼誇張。","asset":"x.jpg"}]}
    assert_no_internal_terms(ep); validate_episode(ep)
if __name__=="__main__":
    test_tts_marker_blocked(); test_clean_passes(); print("ok")
