import json
import tempfile
import unittest
from pathlib import Path

from scripts.story_pages import build_pages, prepare_native_fallback_page, split_summary_lines


def _sanitize(value):
    return " ".join(str(value or "").split())


def _assign_layouts(pages):
    for page in pages:
        page.setdefault("layout", "evidence")
    return {"evidence": len(pages)}


class StoryPageConstructionTests(unittest.TestCase):
    def test_native_fallback_clears_stale_broll_selection_but_preserves_scene_content(self):
        original = {
            "big": "Ethereum 的 DeFi 與穩定幣",
            "lines": ["穩定幣供應量與 DeFi 使用情境"],
            "visual_type": "broll",
            "composition": "split_panel",
            "_visual_asset_path": "assets/rejected-broll.mp4",
            "_visual_asset_source": "pixabay",
            "_broll_composition_assigned": True,
            "notebooklm_slide_path": "notebooklm_studio/page-5.png",
            "dialogue": [{"role": "男", "text": "原生動態版必須保留原本口播。"}],
        }
        fallback = prepare_native_fallback_page(original)

        self.assertEqual(fallback["composition"], "full_bleed")
        self.assertIsNone(fallback["_visual_asset_path"])
        self.assertEqual(fallback["_visual_asset_source"], "native")
        self.assertNotIn("_broll_composition_assigned", fallback)
        self.assertEqual(fallback["big"], original["big"])
        self.assertEqual(fallback["lines"], original["lines"])
        self.assertEqual(fallback["dialogue"], original["dialogue"])
        self.assertEqual(fallback["notebooklm_slide_path"], original["notebooklm_slide_path"])
        self.assertEqual(original["_visual_asset_path"], "assets/rejected-broll.mp4")

    def test_summary_is_split_without_empty_fragments(self):
        self.assertEqual(
            split_summary_lines("第一點，第二點。；第三點", _sanitize),
            ["第一點", "第二點", "第三點"],
        )
        self.assertEqual(split_summary_lines("", _sanitize), ["今日最關鍵的一件事"])

    def test_story_pages_preserve_dialogue_visual_direction_and_notebooklm_provenance(self):
        story = {
            "topic_title": "穩定幣跨鏈流向",
            "topic_summary": "先看發行量，再看實際流向。",
            "opening": [{"role": "女", "text": "先從數據開始。"}],
            "slides": [{
                "big": "Ethereum 與 Tron",
                "visual_type": "broll",
                "composition": "full_bleed",
                "visual_query": "stablecoin transfer network visualization",
                "visual_prompt": "show cross-chain stablecoin flows",
                "dialogue": [{"role": "男", "text": "兩條鏈的使用情境不同。"}],
                "notebooklm_slide_path": "notebooklm_studio/page-1.png",
                "notebooklm_slide_sha256": "abc123",
                "notebooklm_slide_page": 1,
                "notebooklm_slide_score": 0.82,
                "visual_direction": {"layout": "comparison"},
            }],
            "closing_title": "真正的受益者",
            "closing_summary": "不能只看供應量。",
            "closing": [{"role": "女", "text": "還要看結算與轉帳。"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            audit_path = Path(directory) / "story_layout_audit.json"
            pages = build_pages(
                story,
                sanitize_text=_sanitize,
                assign_story_layouts=_assign_layouts,
                audit_path=str(audit_path),
                logger=lambda _message: None,
            )
            audit = json.loads(audit_path.read_text(encoding="utf-8"))

        self.assertEqual(len(pages), 3)
        self.assertEqual(pages[1]["dialogue"], story["slides"][0]["dialogue"])
        self.assertEqual(pages[1]["visual_query"], story["slides"][0]["visual_query"])
        self.assertEqual(pages[1]["notebooklm_slide_path"], "notebooklm_studio/page-1.png")
        self.assertEqual(pages[1]["notebooklm_slide_sha256"], "abc123")
        self.assertEqual(pages[1]["visual_direction"], {"layout": "comparison"})
        self.assertEqual(pages[2]["lines"], ["不能只看供應量"])
        self.assertEqual(audit["slide_count"], 3)
        self.assertEqual(audit["distinct_layout_count"], 1)

    def test_invalid_story_degrades_to_a_single_safe_opening_page(self):
        with tempfile.TemporaryDirectory() as directory:
            pages = build_pages(
                None,
                sanitize_text=_sanitize,
                assign_story_layouts=_assign_layouts,
                audit_path=str(Path(directory) / "audit.json"),
                logger=lambda _message: None,
            )
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0]["big"], "今日市場深度聚焦")
        self.assertEqual(pages[0]["lines"], ["今日最關鍵的一件事"])


if __name__ == "__main__":
    unittest.main()
