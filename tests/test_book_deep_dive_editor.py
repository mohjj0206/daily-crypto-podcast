import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EDITOR = ROOT / "docs" / "book-deep-dive-editor" / "index.html"


class BookDeepDiveEditorTests(unittest.TestCase):
    def test_visual_layout_duration_motion_and_category_controls_are_explained(self):
        html = EDITOR.read_text(encoding="utf-8")
        for value in ("left_wide", "right_wide", "full_background", "full_overlay"):
            self.assertIn('value="' + value + '"', html)
        self.assertIn('id="positionDemo"', html)
        self.assertIn('id="motionDemo"', html)
        self.assertIn('id="motionHelp"', html)
        self.assertIn('id="categoryHelp"', html)
        self.assertIn('id="playFullVideo"', html)
        self.assertIn("detectVideoDuration", html)
        self.assertIn("source_duration_seconds", html)
        self.assertIn("完整素材", html)

    def test_editor_offers_pixabay_url_and_local_mp4_modes(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('id="mediaSource"', html)
        self.assertIn('value="pixabay"', html)
        self.assertIn('value="upload"', html)
        self.assertIn('id="pixabayUrl"', html)
        self.assertIn("不會提交到 GitHub", html)


    def test_ep01_has_curated_paragraph_level_pixabay_assets(self):
        import json
        manifest = json.loads((ROOT / "assets" / "book_deep_dive" / "crypto_king" / "assets.json").read_text(encoding="utf-8"))
        script = (ROOT / "episodes" / "crypto_king" / "BOOK_DEEP_DIVE_SCRIPT.TXT").read_text(encoding="utf-8")
        self.assertEqual(manifest["episode_id"], "crypto_king")
        self.assertGreaterEqual(len(manifest["assets"]), 14)
        ids = [item["id"] for item in manifest["assets"]]
        self.assertEqual(len(ids), len(set(ids)))
        anchors = set()
        positions = {}
        for item in manifest["assets"]:
            self.assertIn(item["anchor_text"], script)
            key = (item["chapter"], item["anchor_text"])
            self.assertNotIn(key, anchors)
            anchors.add(key)
            if item.get("media_source") == "pixabay":
                self.assertRegex(item["source_url"], r"^https://pixabay\.com/videos/.+-[0-9]+/$")
                self.assertEqual(item.get("license_name"), "Pixabay Content License")
            chapter = item["chapter"]
            if chapter in positions:
                self.assertEqual(positions[chapter], item.get("position", "right"))
            positions[chapter] = item.get("position", "right")
        plan = (ROOT / "assets" / "book_deep_dive" / "crypto_king" / "VISUAL_ASSET_RESEARCH.md").read_text(encoding="utf-8")
        self.assertIn("史實校正", plan)
        self.assertIn("原創圖卡", plan)

    def test_saved_assets_match_paragraphs_by_anchor_substring(self):
        import json
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn("function assetMatchesParagraph(asset,line,chapterIndex)", html)
        self.assertIn("normalizeAnchorText(line).includes(anchor)", html)
        self.assertIn("visualAssigned(chapterIndex,paragraphIndex)", html)
        manifest = json.loads((ROOT / "assets" / "book_deep_dive" / "crypto_king" / "assets.json").read_text(encoding="utf-8"))
        chapter_one = [item for item in manifest["assets"] if int(item["chapter"]) == 1]
        self.assertGreaterEqual(len(chapter_one), 2)
        self.assertTrue(all(item["anchor_text"] for item in chapter_one))
        self.assertIn("系統依旁白錨點自動對應已保存素材", html)

    def test_book_deep_dive_connects_first_but_requires_manual_episode_load(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('id="loadEpisode"', html)
        self.assertIn('連線 GitHub', html)
        self.assertIn('請選擇要載入的集數', html)
        self.assertIn('async function loadSelectedEpisode()', html)
        self.assertIn('連線不會自動讀取腳本或素材', html)
        self.assertIn('集數已變更，尚未載入。', html)

    def test_selected_paragraph_materials_show_image_and_video_previews(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('media.controls=true', html)
        self.assertIn('media.poster=asset.thumbnail_url', html)
        self.assertIn('asset._url||asset.preview_url||asset.thumbnail_url', html)
        self.assertIn('尚無可用預覽圖', html)
        self.assertIn('width:160px;height:104px', html)

    def test_inline_editor_javascript_has_valid_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is not installed in this test environment")
        html = EDITOR.read_text(encoding="utf-8")
        scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.DOTALL)
        self.assertTrue(scripts, "editor inline JavaScript block was not found")
        with tempfile.TemporaryDirectory() as directory:
            script_path = Path(directory) / "book-deep-dive-editor.js"
            script_path.write_text("\n".join(scripts), encoding="utf-8")
            result = subprocess.run(
                [node, "--check", str(script_path)],
                capture_output=True,
                text=True,
                timeout=20,
            )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_chapter_selection_is_preserved_when_options_are_rebuilt(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('const s=$("chapter"),previous=s.value', html)
        self.assertIn('s.value=previous', html)
        self.assertIn('else if(chapters.length)s.value="0"', html)

    def test_chapter_dropdown_and_timeline_share_selection_state(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('function syncChapterSelection()', html)
        self.assertIn('$("chapter").onchange=syncChapterSelection', html)
        self.assertIn('syncChapterSelection();if(selected>=0)preview()', html)

    def test_mini_story_hides_book_episode_selector_and_loads_by_source_hash(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('id="episodeField"', html)
        self.assertIn("function syncPipelineEpisodeControls()", html)
        self.assertIn('$("episodeField").classList.toggle("hidden",mini)', html)
        self.assertIn('$("loadEpisode").classList.toggle("hidden",mini)', html)
        self.assertIn("Mini Story 版本（依原稿 SHA-256 自動識別，不需選集）", html)
        self.assertIn("Mini Story 不使用 EP01／EP02 選集", html)
        self.assertIn('$("pipeline").value==="mini_story"', html)

    def test_editor_supports_mini_story_source_bound_asset_manifests(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('id="pipeline"', html)
        self.assertIn('value="mini_story"', html)
        self.assertIn('CHATGPT_MINI_STORY.json', html)
        self.assertIn('source.sha256', html)
        self.assertIn('assets/"+$("pipeline").value+"/"+ep()+"/', html)


    def test_cache_library_uses_fullscreen_dialog_and_wide_responsive_grid(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('id="libraryDialog" class="libraryDialog"', html)
        self.assertIn('id="openLibrary"', html)
        self.assertIn('grid-template-columns:repeat(5,minmax(0,1fr))', html)
        self.assertIn('width:min(96vw,1780px)', html)
        self.assertNotIn('max-height:420px', html)

    def test_cache_library_supports_large_preview_dialog_and_video_controls(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('id="libraryPreviewDialog"', html)
        self.assertIn('function previewLibraryAsset(item)', html)
        self.assertIn('function previewLibraryAsset(item)', html)
        self.assertIn('const media=document.createElement("img");', html)
        self.assertIn('media.src=item._preview_url', html)
        self.assertIn('image.onclick=()=>previewLibraryAsset(item)', html)

    def test_cache_library_cards_show_added_state_and_lazy_load_previews(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('image.loading="lazy"', html)
        self.assertIn('button.disabled=assets.some', html)
        self.assertIn('已加入本集', html)

    def test_visual_workspace_navigation_and_paragraph_click_are_wired(self):
        html = EDITOR.read_text(encoding="utf-8")
        editor_url = "https://mohjj0206.github.io/daily-crypto-podcast/book-deep-dive-editor/"
        self.assertGreaterEqual(html.count('href="' + editor_url + '"'), 2)
        self.assertIn('$("visualDashboard").style.display="none";$("visualParagraphWorkspace").style.display="block";', html)
        self.assertIn('btn.onclick=()=>openVisualParagraph(ci,pi)', html)
        self.assertIn('$("visualBackHome").onclick=()=>renderVisualEpisodeOverview()', html)

    def test_editor_uses_chapter_and_paragraph_first_asset_workflow(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('id="chapterNav"', html)
        self.assertIn('id="paragraphGrid"', html)
        self.assertIn("先選章節與段落，再挑選素材", html)
        self.assertIn('function openLibraryForParagraph(chapterIndex,paragraphIndex,query)', html)
        self.assertIn('selectedParagraphIndex=paragraphIndex', html)

    def test_each_paragraph_displays_keyword_suggestions_and_quick_asset_search(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn("function suggestedKeywords(text)", html)
        self.assertIn("建議搜尋關鍵詞", html)
        self.assertIn("依此段找素材", html)
        self.assertIn("KEYWORD_RULES", html)

    def test_cache_asset_is_bound_to_the_selected_paragraph(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('const paragraph=selectedParagraphIndex>=0?chapters[chapter]?.dialogue?.[selectedParagraphIndex]||"":"";', html)
        self.assertIn('chapter,anchor_text:paragraph', html)
        self.assertIn('terms.some(term=>text.includes(term))', html)

    def test_editor_allows_multiple_assets_per_scene_and_keeps_anchor_identity(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('同一幕可指定多筆素材', html)
        self.assertIn('duplicateAnchor', html)
        self.assertNotIn('此幕已有手動視覺素材', html)


    def test_editor_has_one_click_missing_asset_backfill(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('id="visualAutoCurate"', html)
        self.assertIn("dispatchAutoCuration()", html)
        self.assertIn('mode:"missing_only"', html)
        self.assertIn("Actions: Read and write", html)

    def test_editor_overview_shows_per_paragraph_media_previews_and_coverage(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn("visualParagraphPreviews", html)
        self.assertIn("coveredParagraphs", html)
        self.assertIn("自動補齊缺少素材", html)

    def test_editor_loads_preview_index_from_asset_curation_workflow(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('"book_deep_dive_asset_curation.yml","pixabay_asset_collector.yml"', html)

    def test_mini_story_uses_same_visual_dashboard_and_paragraph_plan(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('await readVisualPlan();', html)
        self.assertIn('window.__miniStoryRaw=JSON.stringify(pkg)', html)
        self.assertIn('document.body.classList.add("visual-workspace")', html)
        self.assertIn('populateChapters();renderVisualEpisodeOverview()', html)
        self.assertIn('if($("pipeline").value==="mini_story"){const pkg=JSON.parse(window.__miniStoryRaw||"{}")', html)

    def test_mini_story_auto_backfill_uses_only_unassigned_licensed_cache_assets(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('const mini=$("pipeline").value==="mini_story",button=$("visualAutoCurate")', html)
        self.assertIn('if(visualAssigned(ci,pi).length||seenAnchors.has(anchorKey))return', html)
        self.assertIn('!used.has(item.asset_key)&&licenseOk.has(item.license_status)', html)
        self.assertIn('best.score<2', html)
        self.assertIn('await saveAll()', html)
        self.assertIn('library_asset_key:key', html)

    def test_mini_story_auto_layout_preserves_pipeline_and_supported_positions(self):
        html = EDITOR.read_text(encoding="utf-8")
        self.assertIn('const mini=$("pipeline").value==="mini_story"', html)
        self.assertIn('pipeline:$("pipeline").value', html)
        self.assertIn('timeline:"left",process:"right",comparison:"left"', html)
        self.assertIn('安全檢查失敗：編排過程意外改動素材來源或段落指派', html)
        self.assertIn('請先保存，再執行自動編排', html)
        self.assertIn('但尚未保存至 GitHub', html)


    def test_ep03_titled_bracketed_sections_load_as_narration_chapters(self):
        import json
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is not installed in this test environment")
        html = EDITOR.read_text(encoding="utf-8")
        script = (ROOT / "episodes" / "book-4c76b6c24fee" / "BOOK_DEEP_DIVE_SCRIPT.TXT").read_text(encoding="utf-8")
        match = re.search(
            r"(function parseChapters\(text\)\{.*?\n\})\nasync function loadScript",
            html,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(match, "Book Deep Dive chapter parser was not found")
        parser_source = match.group(1) + "; return parseChapters(text);"
        runner = (
            "const parse = new Function('text', "
            + json.dumps(parser_source)
            + "); const rows = parse("
            + json.dumps(script, ensure_ascii=False)
            + "); process.stdout.write(JSON.stringify(rows));"
        )
        result = subprocess.run(
            [node, "-e", runner],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        chapters = json.loads(result.stdout)
        self.assertEqual(len(chapters), 9, [item["full"] for item in chapters])
        self.assertIn("量子恐慌讓市場重新定價", chapters[0]["title"])
        self.assertIn("財富浪潮不是投資保證書", chapters[1]["title"])
        self.assertIn("資本結構換手", chapters[2]["title"])
        self.assertIn("長期主義", chapters[6]["title"])
        self.assertIn("下本好書見", chapters[8]["dialogue"][-1] if chapters[8]["dialogue"] else "")
        self.assertTrue(all(item["dialogue"] for item in chapters))
        self.assertFalse(any("研究來源與資料使用說明" in item["full"] for item in chapters))

if __name__ == "__main__":
    unittest.main()
