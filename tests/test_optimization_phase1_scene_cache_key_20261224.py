"""優化第一階段第4步：scene clip cache key 補 asset/程式指紋。

舊 key 只含規格＋手寫版本字串：同規格換素材誤重用舊 clip、
改程式忘 bump 字串重用舊畫面。本測試鎖四種形狀：
同規格同素材必 hit（key 相同且 cacheable）、換素材必 miss、
改程式指紋必 miss、asset 指紋 unknown 不 hit（cacheable=False）。
"""
from media.scene_engine.compose import (
    file_fingerprint, program_fingerprint, scene_clip_cache_key,
)

SCENE = {
    "scene_type": "photo", "duration_sec": 12.0,
    "text_spec": {"kicker": "市場焦點", "title": "恐懼指數只剩10",
                  "lines": ["121億美元選擇權聖誕到期"]},
    "asset_id": "AST-test-001",
    "overlay_techniques": ["v2_fear_gauge"],
}


def _write(path, data):
    path.write_bytes(data)
    return str(path)


def test_same_spec_same_asset_hits(tmp_path):
    asset = _write(tmp_path / "a.jpg", b"same-asset-bytes" * 100)
    k1, c1, _ = scene_clip_cache_key(SCENE, asset, prog_fingerprint="P1")
    k2, c2, _ = scene_clip_cache_key(SCENE, asset, prog_fingerprint="P1")
    assert c1 and c2 and k1 == k2


def test_swapped_asset_misses(tmp_path):
    a = _write(tmp_path / "a.jpg", b"asset-A" * 100)
    b = _write(tmp_path / "b.jpg", b"asset-B" * 100)
    k1, _, _ = scene_clip_cache_key(SCENE, a, prog_fingerprint="P1")
    k2, _, _ = scene_clip_cache_key(SCENE, b, prog_fingerprint="P1")
    assert k1 != k2
    # 同路徑內容被換掉（同規格換素材）也必須 miss
    _write(tmp_path / "a.jpg", b"asset-A-replaced" * 100)
    k3, _, _ = scene_clip_cache_key(SCENE, a, prog_fingerprint="P1")
    assert k3 != k1


def test_program_fingerprint_change_misses(tmp_path):
    asset = _write(tmp_path / "a.jpg", b"same-asset-bytes" * 100)
    k1, _, _ = scene_clip_cache_key(SCENE, asset, prog_fingerprint="P1")
    k2, _, _ = scene_clip_cache_key(SCENE, asset, prog_fingerprint="P2")
    assert k1 != k2


def test_unknown_asset_fingerprint_never_hits(tmp_path):
    missing = str(tmp_path / "nope.jpg")
    assert file_fingerprint(missing) == "unknown"
    _, cacheable, parts = scene_clip_cache_key(
        SCENE, missing, prog_fingerprint="P1")
    assert cacheable is False
    assert parts["asset_fingerprint"] == "unknown"
    _, cacheable_none, _ = scene_clip_cache_key(
        SCENE, None, prog_fingerprint="P1")
    assert cacheable_none is False


def test_program_fingerprint_is_content_based(tmp_path):
    m1 = _write(tmp_path / "mod.py", b"print('v1')\n")
    fp1 = program_fingerprint([m1])
    assert fp1 == program_fingerprint([m1])
    _write(tmp_path / "mod.py", b"print('v2')\n")
    assert program_fingerprint([m1]) != fp1
