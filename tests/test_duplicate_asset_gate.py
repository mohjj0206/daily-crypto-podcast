from media.strict_review_gate import duplicate_asset_reasons, enforce_strict_review_gate, strict_review_reasons
def test_duplicate_blocked():
    assert duplicate_asset_reasons([{"asset_id":"AST-1"},{"asset_id":"AST-1"}])
    assert any("duplicate_asset_in_video" in r for r in strict_review_reasons(scenes=[{"material_source":"x.jpg"},{"material_source":"x.jpg"}]))
def test_distinct_and_exempt_ok():
    assert not duplicate_asset_reasons([{"asset_id":"AST-1"},{"asset_id":"AST-2"}])
    assert not duplicate_asset_reasons([{"asset_path":"host_library/a.mp4"}]*2)
def test_enforce_hard_blocks_even_unlisted():
    try:
        enforce_strict_review_gate(scenes=[{"asset_id":"A"},{"asset_id":"A"}],privacy="unlisted")
        assert False
    except RuntimeError:
        pass
