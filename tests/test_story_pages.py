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
                "book_manual_image": {
                    "id": "manual_clip",
                    "path": "assets/book_deep_dive/demo/clip.mp4",
                    "media_type": "video",
                    "duration_seconds": 8,
                    "source_start_seconds": 2,
                    "source_end_seconds": 10,
                },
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
        self.assertEqual(pages[1]["book_manual_image"]["media_type"], "video")
        self.assertEqual(pages[1]["manual_visual_assets"][0]["id"], "manual_clip")
        self.assertEqual(pages[1]["book_manual_image"]["source_start_seconds"], 2)
        self.assertEqual(pages[2]["lines"], ["不能只看供應量"])
        self.assertEqual(audit["slide_count"], 3)
        self.assertEqual(audit["distinct_layout_count"], 1)

    def test_story_pages_preserve_structured_visual_evidence_for_revideo(self):
        visual_elements = {
            "cards": [{"label": "USDT", "value": "1,000 億美元"}],
            "events": [{"date": "2024", "title": "發行量成長"}],
            "left_points": ["手續費低"],
            "right_points": ["流動性較低"],
            "source": "官方鏈上資料",
        }
        slide = {
            "big": "不同公鏈的穩定幣優勢",
            "layout": "comparison",
            "dialogue": [{"role": "女", "text": "核准旁白不得被改寫。"}],
            "visual_elements": visual_elements,
            "events": [{"date": "2024", "title": "供給增加"}],
            "left_points": ["低成本"],
            "right_points": ["高流動性"],
            "source_citations": [{"source_id": "source-1", "title": "官方資料"}],
            "evidence_facts": [{"claim": "供給量", "value": "1,000 億美元"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            pages = build_pages(
                {"topic_title": "測試", "slides": [slide]},
                sanitize_text=_sanitize,
                assign_story_layouts=_assign_layouts,
                audit_path=str(Path(directory) / "audit.json"),
                logger=lambda _message: None,
            )
        page = pages[1]
        self.assertEqual(page["visual_elements"], visual_elements)
        self.assertEqual(page["events"], slide["events"])
        self.assertEqual(page["left_points"], slide["left_points"])
        self.assertEqual(page["right_points"], slide["right_points"])
        self.assertEqual(page["source_citations"], slide["source_citations"])
        self.assertEqual(page["evidence_facts"], slide["evidence_facts"])
        self.assertEqual(page["dialogue"], slide["dialogue"])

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

    def test_multiple_manual_visual_assets_survive_story_page_construction(self):
        story = {
            "topic_title": "測試",
            "slides": [{
                "big": "同一幕多素材",
                "lines": ["第一個證據", "第二個證據"],
                "dialogue": [("女", "第一個錨點"), ("男", "第二個錨點")],
                "manual_visual_assets": [
                    {"id": "one", "path": "one.jpg", "start_seconds": 1},
                    {"id": "two", "path": "two.jpg", "start_seconds": 8},
                ],
            }],
        }
        pages = build_pages(story, sanitize_text=lambda value: value,
            assign_story_layouts=lambda _pages: {"evidence": 1},
            audit_path=str(Path(tempfile.gettempdir()) / "story-pages-manual-assets-test.json"),
            logger=lambda _message: None)
        self.assertEqual([item["id"] for item in pages[1]["manual_visual_assets"]], ["one", "two"])


if __name__ == "__main__":
    unittest.main()
