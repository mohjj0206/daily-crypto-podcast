"""素材系統重整回歸測試（Mo 2026-12-18）。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from media.material_system import (license_allowed, overlap_gate_reasons,
                                   overlap_rate, zh_keywords_for)
from media.scene_engine.library import load_library
from media.scene_engine.verify import presentation_gate_reasons


def test_license_whitelist():
    assert license_allowed("Pixabay Content License",
                           "commercial_allowed_with_restrictions")
    assert license_allowed("CC BY 2.0", "commercial_allowed_with_restrictions")
    assert not license_allowed("未確認", "review_required")
    assert not license_allowed("CC BY-NC 4.0", "blocked")
    assert not license_allowed("", "")


def test_zh_keywords_expansion():
    kw = zh_keywords_for("european central bank frankfurt building")
    assert "歐洲央行" in kw
    kw = zh_keywords_for("hardware wallet hand", "taipei skyline")
    assert "冷錢包" in kw and "台北" in kw


def test_overlap_gate():
    hist = [{"date": "2026-12-17", "asset_ids": ["a", "b", "c", "d"],
             "combos": ["bar_compare/full", "news_card/full"]}]
    assert overlap_rate(["a", "x"], hist, "asset_ids") == 0.5
    reasons = overlap_gate_reasons(
        ["a", "b", "c", "x"], ["bar_compare/full", "news_card/full"],
        hist, hist)
    assert any(r.startswith("asset_overlap") for r in reasons)
    assert any(r.startswith("presentation_overlap") for r in reasons)
    assert overlap_gate_reasons(["x", "y"], ["radar/full"], hist, hist) == []


def test_media_library_merged_into_daily_library(tmp_path):
    repo = tmp_path
    (repo / "assets" / "scene_library").mkdir(parents=True)
    (repo / "assets" / "scene_library" / "manifest.json").write_text(
        json.dumps({"assets": []}))
    catalog = repo / "assets" / "media_library" / "catalog"
    files = repo / "assets" / "media_library" / "files"
    catalog.mkdir(parents=True)
    files.mkdir(parents=True)
    (files / "abc.mp4").write_bytes(b"x" * 100)
    (catalog / "abc.json").write_text(json.dumps({
        "asset_key": "abc", "media_type": "video",
        "relative_path": "files/abc.mp4", "provider": "Pixabay",
        "title": "european central bank building",
        "search_query": "european central bank frankfurt building",
        "tags": "frankfurt, building", "orientation": "horizontal",
        "license": "Pixabay Content License",
        "license_status": "commercial_allowed_with_restrictions",
        "auto_reuse": True,
        "editorial_group": "Central banks and institutions",
        "sha256": "deadbeef",
    }))
    (catalog / "bad.json").write_text(json.dumps({
        "asset_key": "bad", "media_type": "video",
        "relative_path": "files/abc.mp4", "license": "未確認",
        "license_status": "review_required", "auto_reuse": True,
    }))
    lib = load_library(str(repo / "assets" / "scene_library"))
    ids = [i.id for i in lib.items]
    assert "lib_abc" in ids and "lib_bad" not in ids
    item = lib.get("lib_abc")
    assert "collected_library" in item.categories
    assert "歐洲央行" in item.keywords
    matches = lib.match("歐洲央行維持利率不變", min_score=3)
    assert matches and matches[0].item.id == "lib_abc"


def test_choose_for_line_rotates_and_remembers(tmp_path, monkeypatch):
    monkeypatch.setenv("PRESENTATION_HISTORY_SHORTS_PATH",
                       str(tmp_path / "shorts.json"))
    (tmp_path / "shorts.json").write_text(json.dumps([
        {"date": "2026-12-17",
         "combos": ["vs_cards/full", "bignum_cards/full"]}]))
    from media.presentation_capability import (choose_for_line,
                                               reset_line_episode)
    reset_line_episode("shorts")
    spec = {"title_zh": "退出 vs 進場", "series": [
        {"label": "退出隊列", "value": 144.7, "display": "144.7萬顆"},
        {"label": "進場隊列", "value": 33.7, "display": "33.7萬顆"}]}
    picks = [choose_for_line("shorts", spec)["combo"] for _ in range(3)]
    assert len(set(picks)) == 3  # 同集不重複同一版型
    reset_line_episode("shorts")


def test_shorts_layout_rotation():
    from media.shorts_layout import choose_shorts_layout
    hist = [{"combos": ["data_card_bottom/full"]}]
    pick = choose_shorts_layout("data", history=hist,
                                used_this_episode=["data_card_center"])
    assert pick not in ("data_card_bottom", "data_card_center")


def test_gate_blocks_high_overlap():
    scenes = [{"scene_type": "video", "duration_sec": 10,
               "asset_id": a, "presentation": {"combo": c}}
              for a, c in [("a", "bar_compare/full"),
                           ("b", "news_card/full")]]
    hist = [{"asset_ids": ["a", "b"], "combos": ["bar_compare/full",
                                                 "news_card/full"]}]
    reasons = presentation_gate_reasons(scenes, [], asset_history=hist,
                                        presentation_history=hist)
    assert any("overlap" in r for r in reasons)


def test_collector_topics_expanded():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    pix = json.load(open(os.path.join(
        root, "assets/pixabay_video_keywords.json"), encoding="utf-8"))
    names = {g["name"] for g in pix["groups"]}
    for need in ("Central banks and institutions", "Taiwan scenes",
                 "Exchange and cold wallet practice",
                 "Onchain mining and energy", "Macro markets",
                 "Life metaphors", "Vertical shorts"):
        assert need in names
    com = json.load(open(os.path.join(
        root, "assets/commons_photo_keywords.json"), encoding="utf-8"))
    names = {g["name"] for g in com["groups"]}
    assert {"named_people", "central_bank_buildings",
            "taiwan_landmarks"} <= names
    wf = open(os.path.join(
        root, ".github/workflows/pixabay_asset_collector.yml"),
        encoding="utf-8").read()
    assert wf.count("- cron:") >= 4  # 每天多次
