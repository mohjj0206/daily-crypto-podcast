"""好書/教學線 2026-12-18 調整核對補強（任務A）。

跨集素材硬排除、slide 版型寫入歷史、test 不登記 VID、
雲端瀏覽器原則入文件；意義閘門另見
test_meaning_gate_all_lines_20261218.py。
"""
import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
def read(p): return (ROOT / p).read_text(encoding="utf-8")

class BookPipelineAuditTests(unittest.TestCase):
    def test_curation_excludes_other_episodes_assets(self):
        s = read("scripts/book_deep_dive_asset_curation.py")
        self.assertIn('glob("*/assets.json")', s)
        self.assertIn("other_manifest.parent.name == episode_id", s)
        self.assertIn("fresh = [r for r in candidates", s)

    def test_slide_layouts_recorded_to_history(self):
        self.assertIn("_slide_layout_counts", read("scripts/story_pages.py"))
        s = read("build_minimal_story.py")
        self.assertIn('f"slide-{name}"', s)
        self.assertIn("record_line_episode_best_effort", s)

    def test_book_workflow_test_mode_not_register_vid(self):
        s = read(".github/workflows/book_deep_dive.yml")
        self.assertIn("video-type: book", s)
        self.assertIn("test-mode: ${{ inputs.test_mode", s)

    def test_editor_haystack_includes_zh_en_tags(self):
        s = read("media/broll_query.py")
        self.assertIn('asset.get("tags_zh")', s)
        self.assertIn('asset.get("tags_en")', s)

    def test_cloud_browser_rule_documented(self):
        s = read("docs/BOOK_DEEP_DIVE_AUTOMATION_PLAYBOOK.md")
        self.assertIn("雲端瀏覽器原則", s)
        self.assertIn("不用 Mo 手機", s)

if __name__ == "__main__":
    unittest.main()
