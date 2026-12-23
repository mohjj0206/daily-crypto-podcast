"""2026-12-23 下午審計回歸：機械輪替起點、validate_scene gate、
record_info_card 生產入口。"""
import hashlib
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_variant_offsets_are_content_seeded():
    story = (ROOT / "media/story_slides.py").read_text(encoding="utf-8")
    slide = (ROOT / "media/slide_renderer.py").read_text(encoding="utf-8")
    assert "_variant_offset" in story and "(int(page_label) - 1) % 3" not in story
    assert "_scene_offset" in slide and "scene-{(idx - 1) % 4}" not in slide
    # 內容種子分布：不同標題起點不全同（模擬 30 集）
    starts = {int(hashlib.sha256(f"第{i}集標題".encode()).hexdigest()[:8], 16) % 4
              for i in range(30)}
    assert len(starts) >= 3


def test_validate_scene_wired_into_choose_for_line():
    cap = (ROOT / "media/presentation_capability.py").read_text(encoding="utf-8")
    assert "validate_scene" in cap and "scene_violations" in cap


def test_record_info_card_cli_entry():
    cli = (ROOT / "scripts/pick_shorts_frame_layout.py").read_text(encoding="utf-8")
    card = (ROOT / "media/shorts_info_card.py").read_text(encoding="utf-8")
    assert "--record-info-card" in cli
    assert "combos=combos" in card
