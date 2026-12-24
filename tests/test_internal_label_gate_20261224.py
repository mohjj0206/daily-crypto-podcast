from media.strict_review_gate import internal_label_reasons, enforce_strict_review_gate
import pytest

def test_crosstalk_role_labels_caught():
    scenes=[{"slide_title":"保管功課","badge":"逗哏"},{"label":"捧哏"}]
    reasons=internal_label_reasons(scenes,"daily")
    assert len(reasons)==2 and all(r.startswith("internal_label_on_screen") for r in reasons)

def test_process_words_and_technique_ids_caught():
    scenes=[{"chapter":"衝突開場"},{"headline":"hook"},{"overlay_text":"v2_crosstalk_rhythm"},
            {"presentation_spec":{"label":"storyboard"}},{"callout":"編輯註解"}]
    assert len(internal_label_reasons(scenes))==5

def test_normal_audience_text_not_flagged():
    scenes=[{"slide_title":"保管功課","chapter":"回到量子這條線","label":"比特汪"},
            {"slide_title":"9家機構聯手防量子","headline":"以太喵","label":"恐懼指數 10"}]
    assert internal_label_reasons(scenes)==[]

def test_narration_not_scanned():
    assert internal_label_reasons([{"text":"比特汪是逗哏，以太喵是捧哏"}])==[]

def test_enforce_blocks_even_unlisted():
    with pytest.raises(RuntimeError):
        enforce_strict_review_gate(scenes=[{"badge":"逗哏"}],privacy="unlisted")
