"""scene_engine.library：manifest 載入（兩種格式）、匹配門檻、署名。"""
import json

from media.scene_engine.library import attribution_lines, load_library, match


def _write_manifests(tmp_path):
    scene_dir = tmp_path / "assets" / "scene_library"
    scene_dir.mkdir(parents=True)
    (scene_dir / "manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "items": [
            {"id": "btc_mining_video", "type": "video", "file": "mining.mp4",
             "title_zh": "比特幣礦場", "keywords": ["比特幣挖礦", "礦機"],
             "entities": ["比特幣挖礦"], "source_url": "https://example.com/v",
             "creator": "Alice", "license": "CC BY 4.0",
             "attribution_required": True, "credit_line": "Alice / 礦場影片",
             "width": 1920, "height": 1080, "duration_sec": 20,
             "usable_range_sec": [0, 15], "subject_box": None,
             "text_safe_side": "left", "sha256": "abc"},
            {"id": "generic_chart_video", "type": "video", "file": "chart.mp4",
             "title_zh": "交易螢幕", "keywords": ["比特幣"],
             "entities": [], "license": "Pixabay",
             "attribution_required": False},
            {"id": "broken", "type": "video"},  # 缺 file，應被跳過
        ],
    }, ensure_ascii=False), encoding="utf-8")
    pinned_dir = tmp_path / "assets" / "pinned_photos"
    pinned_dir.mkdir(parents=True)
    (pinned_dir / "manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "photos": [
            {"pinned_id": "michael_saylor", "file": "saylor.jpg",
             "entity": "Michael Saylor", "entity_zh": "塞勒（麥可·塞勒）",
             "aliases": ["塞勒", "michael saylor"],
             "creator": "MicroStrategy", "credit": "Saylor Keynote",
             "license": "CC BY 2.0", "attribution_required": True,
             "source_url": "https://commons.wikimedia.org/wiki/File:X.jpg",
             "width": 1920, "height": 1280, "sha256": "def"},
            {"pinned_id": "us_capitol", "file": "capitol.jpg",
             "entity": "United States Capitol", "entity_zh": "美國國會大廈",
             "aliases": ["參議院", "國會大廈"], "creator": "Noclip",
             "credit": "Own work", "license": "Public domain",
             "attribution_required": False,
             "source_url": "https://commons.wikimedia.org/wiki/File:Y.jpg"},
        ],
    }, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def test_load_both_manifest_formats(tmp_path):
    library = load_library(_write_manifests(tmp_path))
    ids = {item.id for item in library.items}
    assert ids == {"btc_mining_video", "generic_chart_video",
                   "michael_saylor", "us_capitol"}
    saylor = library.get("michael_saylor")
    assert saylor.type == "photo" and saylor.pinned
    assert saylor.path.endswith("pinned_photos/saylor.jpg")
    assert library.get("btc_mining_video").duration_sec == 20


def test_entity_exact_match_and_pinned_priority(tmp_path):
    library = load_library(_write_manifests(tmp_path))
    matches = library.match("塞勒再次增持比特幣")
    assert matches and matches[0].item.id == "michael_saylor"
    assert matches[0].has_entity_hit


def test_single_generic_keyword_below_threshold(tmp_path):
    library = load_library(_write_manifests(tmp_path))
    # 只有「比特幣」一個泛用關鍵字命中 generic_chart_video：寧缺勿濫
    matches = library.match("比特幣價格小幅上漲")
    assert all(m.item.id != "generic_chart_video" for m in matches)


def test_keyword_match_above_threshold_and_prefer_type(tmp_path):
    library = load_library(_write_manifests(tmp_path))
    matches = match(library, "比特幣挖礦難度上升，礦機全速運轉",
                    prefer_type="video")
    assert matches and matches[0].item.id == "btc_mining_video"
    assert any(r.startswith("prefer_type") for r in matches[0].reasons)


def test_exclude_ids(tmp_path):
    library = load_library(_write_manifests(tmp_path))
    matches = library.match("塞勒再次增持", exclude_ids={"michael_saylor"})
    assert all(m.item.id != "michael_saylor" for m in matches)


def test_missing_library_is_empty_not_crash(tmp_path):
    library = load_library(tmp_path / "nowhere")
    assert len(library) == 0 and library.warnings
    assert library.match("比特幣") == []


def test_attribution_lines_dedupe_and_skip_public_domain(tmp_path):
    library = load_library(_write_manifests(tmp_path))
    items = [library.get("michael_saylor"), library.get("michael_saylor"),
             library.get("us_capitol"), library.get("btc_mining_video")]
    lines = attribution_lines(items)
    assert len(lines) == 2
    assert any("Saylor Keynote" in line and "CC BY 2.0" in line
               for line in lines)
    assert any("Alice" in line for line in lines)
    assert not any("Own work" in line for line in lines)


def test_generic_keywords_alone_never_match():
    # Mo 2026-12-14 否決硬湊：泛用詞疊加（區塊鏈+網路+科技+市場+資金）
    # 不構成相關性，伺服器/代碼類素材不得靠泛用詞上片。
    from media.scene_engine.library import Library, LibraryItem
    lib = Library(items=[LibraryItem(
        id="server_room", type="video", file="s.mp4",
        keywords=["伺服器", "機房", "區塊鏈", "網路", "科技"])])
    assert lib.match("區塊鏈網路科技市場資金流向值得關注") == []
    assert lib.match("這次駭客攻擊打進交易所機房，伺服器被入侵")


def test_ascii_keyword_word_boundary():
    from media.scene_engine.library import Library, LibraryItem
    lib = Library(items=[LibraryItem(
        id="ai_chip", type="video", file="a.mp4",
        keywords=["AI", "晶片", "輝達"])])
    assert lib.match("available supply remains tight") == []
