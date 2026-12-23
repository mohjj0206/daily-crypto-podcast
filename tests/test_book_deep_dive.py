"""Contract tests for the Book Deep Dive programme and its isolated renderer adapter."""
import json
import os
import re
import unittest
from pathlib import Path

from scripts import book_deep_dive


class _BrollGateEngine:
    """Minimal engine stub feeding a fixed manifest/audit into build_broll_report."""

    def get_episode_manifest(self):
        return [
            {"provider": "Pixabay", "asset_id": "1001", "local_file": "clip-1001.mp4",
             "visual_relevance": {"accepted": False, "score": 0.18}},
            {"provider": "Pixabay", "asset_id": "1002", "local_file": "clip-1002.mp4",
             "visual_relevance": {"accepted": False, "score": 0.19}},
            {"provider": "Pixabay", "asset_id": "img-7", "asset_type": "image",
             "local_file": "img-7.jpg",
             "visual_relevance": {"accepted": True, "method": "OpenCLIP image screening"}},
            {"provider": "asset_library", "asset_id": "library:lib-1",
             "local_file": "lib-1.mp4",
             "visual_relevance": {"accepted": True, "score": 0.31}},
        ]

    def get_episode_audit(self):
        return [
            {"event": "pixabay_visual_screen", "asset_id": "1001",
             "visual_relevance": {"accepted": False, "score": 0.18,
                                  "reason": "visual_similarity_below_threshold"}},
            {"event": "pixabay_visual_screen", "asset_id": "1002",
             "visual_relevance": {"accepted": False, "score": 0.19,
                                  "reason": "visual_similarity_below_threshold"}},
            {"event": "selected", "asset_id": "1001",
             "relevance": {"accepted": True, "score": 4, "reason": "editor_keyword_match"}},
            {"event": "selected", "asset_id": "1002",
             "relevance": {"accepted": True, "score": 3, "reason": "editor_keyword_match"}},
            {"event": "image_selected", "asset_id": "img-7"},
            {"event": "library_visual_screen", "asset_key": "lib-1",
             "visual_relevance": {"accepted": True, "score": 0.31}},
        ]

    def get_episode_audit_summary(self):
        return {}

    def get_episode_stats(self):
        return {}


class BookDeepDivePreflightTests(unittest.TestCase):
    def test_shorts_are_optional_for_main_episode_but_verified_when_present(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "book_deep_dive.py").read_text(encoding="utf-8")
        self.assertIn("book_deep_dive_short.mp4", source)
        self.assertIn('short_video_status = "passed"', source)
        self.assertIn("expected_dimensions=(1080, 1920)", source)
        self.assertIn("{main_video_url}", source)
        self.assertNotIn("Book Deep Dive 必須產生 Shorts", source)
        self.assertIn("for path in (video, thumb, subtitles):", source)

    def test_shorts_selector_uses_complete_excerpts_and_optional_long_form_closing(self):
        import ast

        source_path = Path(__file__).resolve().parents[1] / "build_minimal_story.py"
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_select_minimal_short_story_pages"
        )
        namespace = {}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(source_path), "exec"), namespace)
        select_pages = namespace["_select_minimal_short_story_pages"]

        pages = [
            {"id": "opening", "dur": 90.0},
            {"id": "long-middle", "dur": 400.0},
            {"id": "closing", "dur": 88.4},
        ]
        selected = select_pages(pages, max_duration=172.0)
        self.assertEqual([item["id"] for item in selected], ["opening"])
        self.assertLessEqual(sum(item["dur"] for item in selected), 172.0)

        pages = [
            {"id": "too-long-opening", "dur": 190.0},
            {"id": "body-a", "dur": 80.0},
            {"id": "body-b", "dur": 70.0},
            {"id": "closing", "dur": 88.0},
        ]
        selected = select_pages(pages, max_duration=172.0)
        self.assertEqual([item["id"] for item in selected], ["body-a", "body-b"])
        self.assertLessEqual(sum(item["dur"] for item in selected), 172.0)

    def test_episode_one_is_a_complete_twenty_minute_preproduction_package(self):
        script = book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8")
        research = book_deep_dive._read_json(book_deep_dive.RESEARCH_PATH)
        package, report = book_deep_dive._build_package(script, research)

        self.assertEqual(report["target_minutes"], 20)
        self.assertEqual(report["chapter_count"], 6)
        self.assertGreater(report["spoken_chars"], 5499)
        self.assertTrue(report["book_intro_required"])
        self.assertGreaterEqual(report["book_intro_dialogue_count"], 4)
        self.assertGreaterEqual(report["spoken_chars"], book_deep_dive.TARGET_MIN_CHARS)
        self.assertLessEqual(report["spoken_chars"], book_deep_dive.TARGET_MAX_CHARS)
        self.assertEqual(len(package["story"]["slides"]), 7)
        self.assertEqual(package["story"]["slides"][0]["chapter_title"], "書本簡介")
        self.assertEqual(package["story"]["slides"][0]["source_sections"], ["書本簡介"])
        self.assertEqual(len({slide["layout"] for slide in package["story"]["slides"]}), 5)
        self.assertEqual(package["source"]["file"], "CHATGPT.TXT")
        self.assertEqual(len(package["source"]["sha256"]), 64)
        renderer_audit = book_deep_dive._validate_renderer_package(script, package)
        self.assertEqual(renderer_audit["spoken_chars"], report["spoken_chars"])
        self.assertEqual(renderer_audit["section_count"], 7)
        self.assertEqual(renderer_audit["slide_count"], 7)

    def test_chapter_slide_points_are_excerpts_of_that_chapters_narration(self):
        original_id = book_deep_dive.EPISODE_ID
        try:
            for episode_id in ("crypto_king", "crypto_politics"):
                book_deep_dive.configure_episode(episode_id)
                script = book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8")
                research = book_deep_dive._read_json(book_deep_dive.RESEARCH_PATH)
                package, _report = book_deep_dive._build_package(script, research)
                slides = package["story"]["slides"]
                self.assertEqual(slides[0]["chapter_title"], "書本簡介")
                seen = set()
                for slide in slides[1:]:
                    with self.subTest(episode=episode_id, chapter=slide["chapter_title"]):
                        spoken = "".join(
                            re.sub(r"\[[A-Za-z_ -]{2,24}\]", "", turn["text"] if isinstance(turn, dict) else turn[1])
                            for turn in slide["dialogue"]
                        )
                        spoken = re.sub(r"\s+", " ", spoken)
                        lines = slide["lines"]
                        self.assertGreaterEqual(len(lines), 2)
                        self.assertLessEqual(len(lines), 3)
                        # 每一幕都顯示同一句通用標語，正是「畫面重點與口播不吻合」的來源。
                        self.assertNotIn("書中敘事 × 歷史脈絡 × 今日延伸", lines)
                        for line in lines:
                            self.assertLessEqual(len(line), 28)
                            self.assertIn(line.rstrip("…"), spoken)
                            self.assertNotIn(line, seen)
                            seen.add(line)
                        # 重點順序與口播順序一致，畫面才能跟著講述內容逐一點亮。
                        positions = [spoken.index(line.rstrip("…")) for line in lines]
                        self.assertEqual(positions, sorted(positions))
        finally:
            book_deep_dive.configure_episode(original_id)

    def test_episode_two_uses_twenty_minute_target_and_splits_into_two_parts(self):
        original_id = book_deep_dive.EPISODE_ID
        try:
            book_deep_dive.configure_episode("crypto_politics")
            script = book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8")
            research = book_deep_dive._read_json(book_deep_dive.RESEARCH_PATH)
            package, report = book_deep_dive._build_package(script, research)
            self.assertEqual(report["target_minutes"], 20)
            self.assertEqual(research["editorial_policy"]["target_minutes_range"], [15, 20])
            self.assertEqual(report["narration_target_chars"], [13000, 15000])
            self.assertEqual(research["editorial_policy"]["accepted_duration_minutes"], {"min": 10, "max": None})
            renderer_env = book_deep_dive._shared_renderer_contract(research)
            self.assertEqual(renderer_env["MINI_STORY_TARGET_SMALL_MIN_CHARS"], "13000")
            self.assertEqual(renderer_env["MINI_STORY_TARGET_SMALL_MAX_CHARS"], "100000")
            self.assertEqual(renderer_env["MINI_STORY_MAX_PRE_TTS_CHARS"], "100000")
            self.assertEqual(renderer_env["MINI_STORY_MAX_NARRATION_MINUTES"], "unlimited")
            book_deep_dive.configure_episode("crypto_king")
            ep01_research = book_deep_dive._read_json(book_deep_dive.RESEARCH_PATH)
            ep01_renderer_env = book_deep_dive._shared_renderer_contract(ep01_research)
            self.assertEqual(ep01_renderer_env["MINI_STORY_TARGET_SMALL_MIN_CHARS"], "4500")
            self.assertEqual(ep01_renderer_env["MINI_STORY_TARGET_SMALL_MAX_CHARS"], "100000")
            self.assertEqual(ep01_renderer_env["MINI_STORY_MAX_NARRATION_MINUTES"], "unlimited")
            book_deep_dive.configure_episode("crypto_politics")
            self.assertGreaterEqual(report["spoken_chars"], 13000)
            self.assertLessEqual(report["spoken_chars"], 15000)
            self.assertEqual(len(package["story"]["slides"]), 7)
            self.assertEqual(package["story"]["slides"][0]["chapter_title"], "書本簡介")
            renderer_audit = book_deep_dive._validate_renderer_package(
                script, package, target_min_chars=13000, target_max_chars=15000
            )
            self.assertEqual(renderer_audit["spoken_chars"], report["spoken_chars"])
            # 全集約 40 分鐘、超過 20 分鐘目標：走拆集邏輯，分上下集。
            parts = book_deep_dive.split_book_episode(script, research)
            self.assertEqual(len(parts), 2)
            self.assertEqual([part["title_suffix"] for part in parts], ["上", "下"])
            self.assertTrue(all(15 <= part["estimated_minutes"] <= 25 for part in parts))
        finally:
            book_deep_dive.configure_episode(original_id)

    def test_book_deep_dive_workflow_exposes_fifteen_and_twenty_minute_modes(self):
        workflow = Path(".github/workflows/book_deep_dive.yml").read_text(encoding="utf-8")
        self.assertIn("- '15'", workflow)
        self.assertIn("- '20'", workflow)
        # EP04 單支 35–40 分鐘旗艦特輯（方案 A）：workflow 另暴露 35/40，
        # 是否拆集仍由各集 editorial_policy 的 split_at_minutes 決定。
        self.assertIn("- '35'", workflow)
        self.assertIn("- '40'", workflow)
        self.assertIn("default: '20'", workflow)
        self.assertIn("BOOK_DEEP_DIVE_MIN_SPEECH_SECONDS", workflow)
        self.assertNotIn("BOOK_DEEP_DIVE_MAX_SPEECH_SECONDS", workflow)
        self.assertNotIn("BOOK_DEEP_DIVE_MAX_DURATION_SECONDS", workflow)
        self.assertIn("BOOK_DEEP_DIVE_MIN_DURATION_SECONDS", workflow)

    def test_manual_image_assets_bind_to_unique_narration_anchor(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_image_assets
        package = {"episode_id": "demo", "story": {"slides": [
            {"dialogue": [{"text": "書本簡介與作者背景。"}]},
            {"dialogue": [{"text": "第一幕談加密貨幣之王這本書。"}]},
            {"dialogue": [{"text": "接著談 Coinbase 的創業歷程。"}]},
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "assets/book_deep_dive/demo/cover.jpg"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"fake-image-bytes")
            manifest = root / "BOOK_DEEP_DIVE_ASSETS.json"
            manifest.write_text(json.dumps({"schema_version": 1, "episode_id": "demo", "assets": [{
                "id": "cover", "file": "assets/book_deep_dive/demo/cover.jpg",
                "anchor_text": "加密貨幣之王", "chapter": 1, "duration_seconds": 8,
            }]}), encoding="utf-8")
            audit = apply_manual_image_assets(package, manifest, root)
            self.assertEqual(audit["asset_count"], 1)
            self.assertEqual(audit["assets"][0]["chapter"], 1)
            self.assertNotIn("book_manual_image", package["story"]["slides"][0])
            self.assertIn("book_manual_image", package["story"]["slides"][1])
            self.assertGreater(package["story"]["slides"][1]["book_manual_image"]["start_fraction"], 0)

    def test_manual_anchor_matches_dialogue_after_chinese_numeral_normalization(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_image_assets
        spoken = "第1個主角是 BIP-360，全名 Pay-to-Merkle-Root。"
        package = {"episode_id": "mini_demo", "story": {"slides": [
            {"dialogue": [("男", spoken)]},
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "assets/mini_story/mini_demo/p2mr.jpg"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"fake-image-bytes")
            manifest = root / "assets/mini_story/mini_demo/assets.json"
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "episode_id": "mini_demo",
                "source_sha256": "abc123",
                "assets": [{
                    "id": "mini_auto_c4_p1",
                    "file": "assets/mini_story/mini_demo/p2mr.jpg",
                    "anchor_text": "第一個主角是 BIP-360，全名 Pay-to-Merkle-Root。",
                    "chapter": 0,
                    "duration_seconds": 8,
                }],
            }), encoding="utf-8")
            audit = apply_manual_image_assets(
                package,
                manifest,
                root,
                episode_id="mini_demo",
                pipeline="mini_story",
                source_sha256="abc123",
            )
            manual = package["story"]["slides"][0]["manual_visual_assets"][0]
            self.assertEqual(audit["status"], "passed")
            self.assertEqual(audit["asset_count"], 1)
            self.assertEqual(manual["anchor_text"], "第一個主角是 BIP-360，全名 Pay-to-Merkle-Root。")
            self.assertEqual(manual["start_fraction"], 0)

    def test_pixabay_video_url_binds_without_committing_a_video_file(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_image_assets
        package = {"episode_id": "demo", "story": {"slides": [
            {"dialogue": [{"text": "書本簡介與作者背景。"}]},
            {"dialogue": [{"text": "主持人介紹圖書館閱讀清單的影像。"}]},
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "assets" / "book_deep_dive" / "demo" / "assets.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "episode_id": "demo",
                "assets": [{
                    "id": "library_clip",
                    "source_url": "https://pixabay.com/videos/reading-list-at-library-library-book-122230/",
                    "anchor_text": "圖書館閱讀清單",
                    "chapter": 1,
                    "duration_seconds": 8,
                    "source_start_seconds": 2,
                    "source_end_seconds": 10,
                }],
            }), encoding="utf-8")
            audit = apply_manual_image_assets(package, manifest, root)
            manual = package["story"]["slides"][1]["book_manual_image"]
            self.assertEqual(audit["asset_count"], 1)
            self.assertIsNone(audit["assets"][0]["file"])
            self.assertEqual(manual["media_type"], "video")
            self.assertEqual(manual["source_url"], "https://pixabay.com/videos/reading-list-at-library-library-book-122230/")
            self.assertEqual(manual["path"], "assets/book_deep_dive/demo/.pixabay_122230.mp4")
            self.assertFalse((root / manual["path"]).exists())

    def test_manual_mp4_assets_bind_to_narration_and_preserve_source_trim(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_image_assets
        package = {"episode_id": "demo", "story": {"slides": [
            {"dialogue": [{"text": "書本簡介與作者背景。"}]},
            {"dialogue": [{"text": "主持人介紹 Coinbase 交易平台的發展歷史。"}]},
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "assets/book_deep_dive/demo/coinbase.mp4"
            video.parent.mkdir(parents=True)
            video.write_bytes(b"fake-mp4-bytes")
            manifest = root / "assets/book_deep_dive/demo/assets.json"
            manifest.write_text(json.dumps({
                "schema_version": 1,
                "episode_id": "demo",
                "assets": [{
                    "id": "coinbase_clip",
                    "file": "assets/book_deep_dive/demo/coinbase.mp4",
                    "anchor_text": "Coinbase 交易平台",
                    "chapter": 1,
                    "duration_seconds": 8,
                    "source_start_seconds": 3.5,
                    "source_end_seconds": 11.5,
                }],
            }), encoding="utf-8")
            audit = apply_manual_image_assets(package, root=root)
            bound = package["story"]["slides"][1]["book_manual_image"]
            self.assertEqual(audit["assets"][0]["media_type"], "video")
            self.assertEqual(bound["media_type"], "video")
            self.assertEqual(bound["source_start_seconds"], 3.5)
            self.assertEqual(bound["source_end_seconds"], 11.5)
            self.assertEqual(bound["duration_seconds"], 8)

    def test_manual_mp4_renders_muted_with_source_trim_and_display_window(self):
        import tempfile
        from media.story_slides import _slide_html
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "clip.mp4"
            video.write_bytes(b"fake-mp4-bytes")
            slide = {
                "big": "Coinbase 上市",
                "lines": ["交易平台的發展"],
                "layout": "evidence",
                "book_manual_image": {
                    "path": str(video),
                    "media_type": "video",
                    "start_seconds": 4,
                    "duration_seconds": 8,
                    "source_start_seconds": 3.5,
                    "source_end_seconds": 11.5,
                    "position": "right",
                    "fit": "contain",
                    "motion": "evidence",
                },
            }
            markup = _slide_html(slide, [], None, "01", slide_duration=20)
            self.assertIn("bookManualImageWindow 8.000s linear 4.000s both", markup)
            self.assertIn("data:video/mp4;base64,", markup)
            self.assertIn("autoplay muted playsinline", markup)
            self.assertIn('data-source-start="3.500"', markup)
            self.assertIn('data-source-end="11.500"', markup)

    def test_manual_video_rejects_non_mp4_and_thumbnail_video(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_image_assets
        package = {"episode_id": "demo", "story": {"slides": [
            {"dialogue": [{"text": "作者介紹。"}]},
            {"dialogue": [{"text": "Coinbase 的發展歷史。"}]},
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "assets/book_deep_dive/demo/clip.mov"
            video.parent.mkdir(parents=True)
            video.write_bytes(b"fake-video")
            manifest = root / "assets.json"
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "demo", "assets": [{
                    "id": "clip", "file": "assets/book_deep_dive/demo/clip.mov",
                    "anchor_text": "Coinbase", "chapter": 1,
                }],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "格式不允許"):
                apply_manual_image_assets(package, manifest, root)

    def test_manual_mp4_cannot_be_used_as_thumbnail(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_image_assets
        package = {"episode_id": "demo", "story": {"slides": [
            {"dialogue": [{"text": "書本簡介。"}]},
            {"dialogue": [{"text": "Coinbase 上市歷史。"}]},
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "assets/book_deep_dive/demo/clip.mp4"
            video.parent.mkdir(parents=True)
            video.write_bytes(b"fake-mp4-bytes")
            manifest = root / "assets.json"
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "demo", "assets": [{
                    "id": "clip", "type": "book_cover",
                    "file": "assets/book_deep_dive/demo/clip.mp4",
                    "anchor_text": "Coinbase", "chapter": 1,
                    "use_as_thumbnail": True,
                }],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "不可直接用作 YouTube 縮圖"):
                apply_manual_image_assets(package, manifest, root)

    def test_episode_scoped_manifest_is_loaded_without_cross_episode_leakage(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_image_assets
        package = {"episode_id": "demo_ep02", "story": {"slides": [
            {"dialogue": [{"text": "第二集書本簡介。"}]},
            {"dialogue": [{"text": "第二集介紹新的交易所歷史。"}]},
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "assets/book_deep_dive/demo_ep02"
            folder.mkdir(parents=True)
            image = folder / "exchange.jpg"
            image.write_bytes(b"image")
            (folder / "assets.json").write_text(json.dumps({
                "schema_version": 1, "episode_id": "demo_ep02", "assets": [{
                    "id": "exchange", "file": "assets/book_deep_dive/demo_ep02/exchange.jpg",
                    "chapter": 1, "anchor_text": "交易所歷史", "duration_seconds": 6,
                }],
            }), encoding="utf-8")
            audit = apply_manual_image_assets(package, root=root)
            self.assertEqual(audit["status"], "passed")
            self.assertEqual(audit["episode_id"], "demo_ep02")
            self.assertEqual(audit["manifest"], "assets/book_deep_dive/demo_ep02/assets.json")
            self.assertEqual(audit["asset_count"], 1)

    def test_manual_image_manifest_rejects_non_unique_anchor(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_image_assets
        package = {"episode_id": "demo", "story": {"slides": [
            {"dialogue": [{"text": "重複錨點"}]},
            {"dialogue": [{"text": "重複錨點"}]},
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "assets/book_deep_dive/demo/cover.jpg"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"fake-image-bytes")
            manifest = root / "BOOK_DEEP_DIVE_ASSETS.json"
            manifest.write_text(json.dumps({"schema_version": 1, "episode_id": "demo", "assets": [{
                "id": "cover", "file": "assets/book_deep_dive/demo/cover.jpg",
                "anchor_text": "重複錨點",
            }]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "唯一對應一幕"):
                apply_manual_image_assets(package, manifest, root)

    def test_manual_image_renderer_uses_timed_side_panel_and_preserves_duration(self):
        import tempfile
        from media.story_slides import _slide_html
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "cover.jpg"
            image.write_bytes(b"test-image-bytes")
            slide = {
                "big": "書籍封面",
                "lines": ["本集閱讀的書籍", "加密貨幣產業歷史"],
                "layout": "evidence",
                "book_manual_image": {
                    "path": str(image),
                    "start_fraction": 0.25,
                    "duration_seconds": 8,
                    "position": "right",
                    "fit": "contain",
                    "motion": "evidence",
                },
            }
            markup = _slide_html(slide, [], None, "01", slide_duration=20)
            self.assertIn("bookManualImageWindow 8.000s linear 5.000s both", markup)
            self.assertIn("book-manual-image-window", markup)
            self.assertIn("data:image/jpeg;base64,", markup)

    def test_selected_book_cover_is_composed_into_episode_thumbnail(self):
        import tempfile
        from unittest.mock import patch
        from PIL import Image, ImageFont

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            episode_id = "demo"
            asset_dir = root / "assets" / "book_deep_dive" / episode_id
            asset_dir.mkdir(parents=True)
            cover_path = asset_dir / "cover.jpg"
            Image.new("RGB", (600, 900), (180, 40, 40)).save(cover_path)
            (asset_dir / "assets.json").write_text(json.dumps({
                "schema_version": 1,
                "episode_id": episode_id,
                "assets": [{
                    "id": "book_cover",
                    "type": "book_cover",
                    "file": f"assets/book_deep_dive/{episode_id}/cover.jpg",
                    "use_as_thumbnail": True,
                }],
            }), encoding="utf-8")
            output = root / "output"
            output.mkdir()
            Image.new("RGB", (1280, 720), (20, 30, 50)).save(output / "book_deep_dive_thumb.jpg")
            research = root / "research.json"
            research.write_text(json.dumps({
                "book": {"title_zh": "加密貨幣之王", "title_original": "Kings of Crypto", "author": "Jeff John Roberts"}
            }), encoding="utf-8")
            default_font = ImageFont.load_default()
            with patch.object(book_deep_dive, "ROOT", root), \
                 patch.object(book_deep_dive, "OUTPUT_DIR", output), \
                 patch.object(book_deep_dive, "RESEARCH_PATH", research), \
                 patch("media_engine.get_system_font_path", return_value="test-font"), \
                 patch("PIL.ImageFont.truetype", return_value=default_font), \
                 patch("PIL.ImageDraw.ImageDraw.text", return_value=None):
                audit = book_deep_dive._apply_book_cover_thumbnail({"episode_id": episode_id})
            self.assertEqual(audit["status"], "applied")
            self.assertEqual(audit["layout"], "title_left_cover_right")
            with Image.open(output / "book_deep_dive_thumb.jpg") as result:
                self.assertEqual(result.size, (1280, 720))
                # The cover is rendered into the reserved right-side region.
                self.assertGreater(result.getpixel((1050, 360))[0], 80)

    def test_thumbnail_rejects_multiple_selected_book_covers(self):
        import tempfile
        from unittest.mock import patch
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "assets" / "book_deep_dive" / "demo"
            folder.mkdir(parents=True)
            Image.new("RGB", (100, 150), "red").save(folder / "one.jpg")
            Image.new("RGB", (100, 150), "blue").save(folder / "two.jpg")
            (folder / "assets.json").write_text(json.dumps({
                "schema_version": 1, "episode_id": "demo", "assets": [
                    {"id": "one", "type": "book_cover", "file": "assets/book_deep_dive/demo/one.jpg", "use_as_thumbnail": True},
                    {"id": "two", "type": "book_cover", "file": "assets/book_deep_dive/demo/two.jpg", "use_as_thumbnail": True},
                ],
            }), encoding="utf-8")
            output = root / "output"
            output.mkdir()
            Image.new("RGB", (1280, 720), "black").save(output / "book_deep_dive_thumb.jpg")
            research = root / "research.json"
            research.write_text(json.dumps({"book": {}}), encoding="utf-8")
            with patch.object(book_deep_dive, "ROOT", root), \
                 patch.object(book_deep_dive, "OUTPUT_DIR", output), \
                 patch.object(book_deep_dive, "RESEARCH_PATH", research):
                with self.assertRaisesRegex(ValueError, "只能指定一張"):
                    book_deep_dive._apply_book_cover_thumbnail({"episode_id": "demo"})

    def test_broll_quality_requires_two_rendered_assets_and_thirty_percent_match(self):
        passed = book_deep_dive.audit_broll_quality({
            "asset_lifecycle": {
                "assets": [
                    {"final_rendered": True, "rendered_seconds": 60, "visual_accepted": True},
                    {"final_rendered": True, "rendered_seconds": 60, "visual_accepted": False},
                    {"final_rendered": True, "rendered_seconds": 60, "visual_accepted": False},
                ]
            }
        })
        self.assertEqual(passed["status"], "passed")
        self.assertAlmostEqual(passed["visual_match_ratio"], 1 / 3, places=3)

        failed = book_deep_dive.audit_broll_quality({
            "asset_lifecycle": {
                "assets": [
                    {"final_rendered": True, "rendered_seconds": 60, "visual_accepted": True},
                    {"final_rendered": True, "rendered_seconds": 60, "visual_accepted": False},
                    {"final_rendered": True, "rendered_seconds": 60, "visual_accepted": False},
                    {"final_rendered": True, "rendered_seconds": 60, "visual_accepted": False},
                ]
            }
        })
        self.assertEqual(failed["status"], "review_required")
        self.assertEqual(failed["reason"], "rendered_broll_visual_match_below_threshold")

    def test_broll_without_visual_acceptance_evidence_cannot_pass(self):
        result = book_deep_dive.audit_broll_quality({
            "asset_lifecycle": {
                "assets": [
                    {"final_rendered": True, "rendered_seconds": 30, "selected": True},
                    {"final_rendered": True, "rendered_seconds": 30, "selected": True},
                ]
            }
        })
        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["reason"], "missing_visual_acceptance_evidence")

    def test_broll_zero_rendered_seconds_with_timeline_coverage_is_accounting_anomaly(self):
        result = book_deep_dive.audit_broll_quality({
            "asset_lifecycle": {
                "accepted_count": 13,
                "downloaded_count": 9,
                "timeline_allocated_count": 0,
                "final_rendered_count": 0,
                "assets": [],
            },
            "timeline": [
                {"slide": 1, "pixabay_seconds": 60.0},
                {"slide": 2, "pixabay_seconds": 60.0},
            ],
        })
        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["reason"], "broll_rendered_seconds_accounting_missing")
        self.assertTrue(result["accounting_anomaly"])
        self.assertEqual(result["timeline_pixabay_seconds"], 120.0)
        self.assertEqual(result["total_rendered_seconds"], 0)

    def test_broll_gate_passes_with_reel_filename_render_events_and_image_rows(self):
        """End to end: reel-named render events + allocation events + an
        image row must produce rendered seconds the gate accepts."""
        import tempfile
        from unittest.mock import patch
        from media import broll_reporting

        with tempfile.TemporaryDirectory() as directory:
            timings = os.path.join(directory, "production_stage_timings.jsonl")
            events = [
                {"stage": "broll_scene_asset_lifecycle", "details": {
                    "slide": 1, "asset_ids": ["1001", "1002"], "final_rendered": True,
                    "accepted_downloaded_assets": [
                        {"asset_id": "1001", "provider": "Pixabay", "local_file": "clip-1001.mp4",
                         "segment_seconds": 5.0, "visual_relevance": {"accepted": False, "score": 0.18}},
                        {"asset_id": "1002", "provider": "Pixabay", "local_file": "clip-1002.mp4",
                         "segment_seconds": 5.0, "visual_relevance": {"accepted": False, "score": 0.19}},
                    ],
                }},
                {"stage": "broll_timeline_allocation", "details": {
                    "slide": 1, "selected_source": "broll", "allocated_seconds": 20.0,
                }},
                {"stage": "broll_scene_render_result", "details": {
                    "slide": 1, "rendered_source": "broll",
                    "rendered_asset": "reel_horizontal_1765000000000_0.mp4",
                    "rendered_seconds": 20.0,
                }},
                {"stage": "broll_scene_asset_lifecycle", "details": {
                    "slide": 2, "asset_ids": ["img-7"], "final_rendered": True,
                    "accepted_downloaded_assets": [
                        {"asset_id": "img-7", "provider": "Pixabay", "asset_type": "image",
                         "local_file": "img-7.jpg", "segment_seconds": 5.0,
                         "visual_relevance": {"accepted": True, "method": "OpenCLIP image screening"}},
                    ],
                }},
                {"stage": "broll_timeline_allocation", "details": {
                    "slide": 2, "selected_source": "broll", "allocated_seconds": 15.0,
                }},
            ]
            with open(timings, "w", encoding="utf-8") as handle:
                for event in events:
                    handle.write(json.dumps(event) + "\n")
            with patch.dict(os.environ, {"PRODUCTION_STAGE_TIMINGS": timings}):
                manifest = broll_reporting.build_broll_report(
                    _BrollGateEngine(), "book_deep_dive",
                    timeline=[
                        {"slide": 1, "pixabay_seconds": 20.0, "source_asset_seconds": [
                            {"asset_id": "1001", "segment_seconds": 5.0},
                            {"asset_id": "1002", "segment_seconds": 5.0},
                        ]},
                        {"slide": 2, "pixabay_seconds": 15.0, "source_asset_seconds": [
                            {"asset_id": "img-7", "segment_seconds": 5.0, "asset_type": "image"},
                        ]},
                    ],
                )
            result = book_deep_dive.audit_broll_quality(manifest)
            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["total_rendered_seconds"], 35.0)
            self.assertAlmostEqual(result["visual_match_ratio"], 1.0)
            self.assertFalse(result["accounting_anomaly"])

    def test_tts_duration_gate_rejects_off_target_before_visual_render(self):
        measured = book_deep_dive.validate_speech_duration(
            [[(0, "a.mp3", "spoken", 45.0), (1, "b.mp3", "spoken", 55.0)]],
            min_seconds=90,
            max_seconds=120,
        )
        self.assertEqual(measured, 100.0)
        with self.assertRaisesRegex(RuntimeError, "Revideo／Playwright"):
            book_deep_dive.validate_speech_duration(
                [[(0, "a.mp3", "spoken", 30.0)]],
                min_seconds=90,
                max_seconds=120,
            )
        with self.assertRaisesRegex(RuntimeError, "超過視覺渲染前置上限"):
            book_deep_dive.validate_speech_duration(
                [[(0, "a.mp3", "spoken", 150.0)]],
                min_seconds=90,
                max_seconds=120,
            )

    def test_shared_renderer_runs_book_tts_gate_before_scene_capture(self):
        source = Path("build_minimal_story.py").read_text(encoding="utf-8")
        gate = source.index("validate_speech_duration(")
        scene_render = source.index("# 2. 用 Revideo 逐幕產生動態畫面")
        self.assertLess(gate, scene_render)
        self.assertIn("BOOK_DEEP_DIVE_MIN_SPEECH_SECONDS", source)

    def test_research_claims_are_linked_to_declared_sources(self):
        research = book_deep_dive._read_json(book_deep_dive.RESEARCH_PATH)
        report = book_deep_dive._validate_research(research)
        self.assertGreaterEqual(report["source_count"], 4)
        source_ids = {item["id"] for item in research["sources"]}
        for claim in research["claims"]:
            self.assertTrue(set(claim["source_ids"]).issubset(source_ids))

    def test_script_has_six_chapters_and_distinct_opening_and_closing(self):
        script = book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8")
        opening, book_intro, closing, acts, topic = book_deep_dive._parse_script(script)
        self.assertEqual(len(acts), 6)
        self.assertGreaterEqual(len(opening), 2)
        self.assertGreaterEqual(len(book_intro), 4)
        self.assertGreaterEqual(sum(len(line["text"]) for line in book_intro), 300)
        self.assertGreaterEqual(len(closing), 2)
        self.assertIn("加密貨幣之王", topic)
        self.assertTrue(all(sum(len(line["text"]) for line in act["dialogue"]) >= 500 for act in acts))

    def test_renderer_isolated_from_existing_mini_story_inputs_and_release(self):
        source = Path("scripts/book_deep_dive.py").read_text(encoding="utf-8")
        self.assertIn('"CHATGPT.TXT", "CHATGPT.txt", "CHATGPT_MINI_STORY.json"', source)
        self.assertIn('"ENABLE_YOUTUBE_UPLOAD": "false"', source)
        self.assertIn('"TEST_MODE": os.environ.get("TEST_MODE", "true")', source)
        self.assertIn('"PYTHONDONTWRITEBYTECODE": "1"', source)
        self.assertIn('"MINI_STORY_PREBUILT_FILE": "BOOK_DEEP_DIVE.json"', source)
        self.assertIn('TemporaryDirectory(prefix=".book_deep_dive_"', source)
        self.assertNotIn("publish_preview_release", source)

    def test_youtube_publish_requires_video_and_visual_qa(self):
        source = Path("scripts/book_deep_dive.py").read_text(encoding="utf-8")
        self.assertIn('if qa.get("status") != "passed" or visual.get("status") != "passed"', source)
        self.assertIn('TEST_MODE=true 禁止 YouTube 上傳', source)
        self.assertIn('ENABLE_YOUTUBE_UPLOAD=true', source)

    def test_workflow_defaults_to_safe_preview_and_runs_visual_qa_before_publish(self):
        workflow = Path(".github/workflows/book_deep_dive.yml").read_text(encoding="utf-8")
        self.assertIn("default: true", workflow)
        self.assertIn("default: false", workflow)
        self.assertIn("scripts.visual_quality_2", workflow)
        self.assertIn("BOOK_DEEP_DIVE_MIN_BROLL_MATCH_RATIO", workflow)
        self.assertIn("if: ${{ success() && inputs.test_mode != true && inputs.enable_youtube_upload == true && steps.publish_interval.outputs.allowed == 'true' }}", workflow)
        self.assertIn("Check Book Deep Dive publish interval", workflow)
        self.assertLess(
            workflow.index("Run final Visual Quality 2.0 validation"),
            workflow.index("Publish to YouTube after all QA gates pass"),
        )

    def test_multiple_manual_assets_can_target_the_same_scene(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_media_assets

        package = {"episode_id": "demo", "story": {"slides": [
            {"dialogue": [{"text": "Coinbase 完成上市，創辦人站在交易所大廳。"}]},
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "assets/book_deep_dive/demo"
            folder.mkdir(parents=True)
            (folder / "listing.jpg").write_bytes(b"image-one")
            (folder / "founder.jpg").write_bytes(b"image-two")
            manifest = folder / "assets.json"
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "demo", "assets": [
                    {"id": "listing", "file": "assets/book_deep_dive/demo/listing.jpg",
                     "chapter": 0, "anchor_text": "Coinbase 完成上市", "duration_seconds": 4},
                    {"id": "founder", "file": "assets/book_deep_dive/demo/founder.jpg",
                     "chapter": 0, "anchor_text": "創辦人站在交易所大廳", "duration_seconds": 5},
                ],
            }), encoding="utf-8")
            audit = apply_manual_media_assets(package, manifest, root)
            bound = package["story"]["slides"][0]["manual_visual_assets"]
            self.assertEqual(audit["asset_count"], 2)
            self.assertEqual([item["id"] for item in bound], ["listing", "founder"])
            self.assertTrue(all(len(item["content_sha256"]) == 64 for item in bound))
            self.assertEqual(package["story"]["slides"][0]["book_manual_image"]["id"], "listing")

    def test_mini_story_manual_assets_are_bound_to_source_hash_and_slide_index(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_media_assets

        source_hash = "a" * 64
        episode_id = "mini_story_" + source_hash[:16]
        package = {"episode_id": episode_id, "story": {"slides": [
            {"dialogue": [("女", "第一幕介紹 Coinbase 的創立。")]},
            {"dialogue": [("男", "第二幕介紹交易所上市。")]},
        ]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "assets/mini_story" / episode_id
            folder.mkdir(parents=True)
            (folder / "founder.jpg").write_bytes(b"image")
            (folder / "assets.json").write_text(json.dumps({
                "schema_version": 1, "pipeline": "mini_story",
                "episode_id": episode_id, "source_sha256": source_hash,
                "assets": [{
                    "id": "founder", "file": f"assets/mini_story/{episode_id}/founder.jpg",
                    "chapter": 0, "anchor_text": "Coinbase 的創立", "duration_seconds": 6,
                }],
            }), encoding="utf-8")
            audit = apply_manual_media_assets(
                package, root=root, episode_id=episode_id,
                pipeline="mini_story", source_sha256=source_hash,
            )
            self.assertEqual(audit["asset_count"], 1)
            self.assertEqual(package["story"]["slides"][0]["manual_visual_assets"][0]["id"], "founder")
            self.assertEqual(package["story"]["slides"][0]["book_manual_image"]["id"], "founder")
            self.assertEqual(len(package["story"]["slides"][0]["manual_visual_assets"][0]["content_sha256"]), 64)
            with self.assertRaisesRegex(ValueError, "原稿版本不符"):
                apply_manual_media_assets(
                    {"episode_id": episode_id, "story": {"slides": [
                        {"dialogue": [("女", "第一幕介紹 Coinbase 的創立。")]},
                    ]}},
                    root=root, episode_id=episode_id, pipeline="mini_story",
                    source_sha256="b" * 64,
                )


    def test_book_chapter_timestamps_exclude_opening_and_closing_render_scenes(self):
        titles = ["書本簡介", "第一章", "第二章", "第三章"]
        timeline = [
            {"start_seconds": 19.56, "title": "開場"},
            {"start_seconds": 75.768, "title": "書本簡介"},
            {"start_seconds": 163.416, "title": "第一章"},
            {"start_seconds": 350.568, "title": "第二章"},
            {"start_seconds": 548.160, "title": "第三章"},
            {"start_seconds": 610.464, "title": "結尾"},
        ]
        chapters = book_deep_dive._build_book_chapter_timestamps(titles, timeline)
        self.assertEqual([item["title"] for item in chapters], [
            "開場：一本書，看懂加密金融的崛起", *titles,
        ])
        self.assertEqual([item["time"] for item in chapters], [
            "00:00", "01:15", "02:43", "05:50", "09:08",
        ])

    def test_book_chapter_timestamps_reject_missing_or_extra_render_scenes(self):
        titles = ["書本簡介", "第一章"]
        with self.assertRaisesRegex(RuntimeError, "預期含開場與結尾"):
            book_deep_dive._build_book_chapter_timestamps(
                titles, [{"start_seconds": 0}, {"start_seconds": 10}],
            )
        with self.assertRaisesRegex(RuntimeError, "嚴格遞增"):
            book_deep_dive._build_book_chapter_timestamps(
                titles, [
                    {"start_seconds": 0}, {"start_seconds": 10},
                    {"start_seconds": 10}, {"start_seconds": 30},
                ],
            )



    def test_episode_one_loads_all_editor_configured_manual_assets(self):
        script = book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8")
        research = book_deep_dive._read_json(book_deep_dive.RESEARCH_PATH)
        package, _report = book_deep_dive._build_package(script, research)
        from scripts.book_deep_dive_assets import apply_manual_image_assets

        manifest = book_deep_dive._read_json(book_deep_dive.ROOT / "assets/book_deep_dive/crypto_king/assets.json")
        library_keys = {
            str(item.get("library_asset_key") or "").strip().lower()
            for item in manifest.get("assets") or []
            if item.get("library_asset_key")
        }
        library_catalog = book_deep_dive.ROOT / "assets/media_library/catalog"
        available_keys = set()
        if library_catalog.is_dir():
            for catalog_file in library_catalog.glob("*.json"):
                try:
                    record = json.loads(catalog_file.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError):
                    continue
                if isinstance(record, dict) and record.get("asset_key"):
                    available_keys.add(str(record["asset_key"]).strip().lower())
        missing_library_keys = library_keys - available_keys
        if missing_library_keys:
            self.skipTest(
                f"EP01 uses {len(library_keys)} encrypted library assets; "
                f"this CI checkout lacks {len(missing_library_keys)} private catalog records"
            )

        audit = apply_manual_image_assets(package, episode_id=research["episode_id"])
        self.assertEqual(research["episode_id"], "crypto_king")
        self.assertEqual(audit["status"], "passed")
        self.assertEqual(audit["manifest"], "assets/book_deep_dive/crypto_king/assets.json")
        manifest = book_deep_dive._read_json(book_deep_dive.ROOT / "assets/book_deep_dive/crypto_king/assets.json")
        expected_ids = {asset["id"] for asset in manifest["assets"]}
        self.assertEqual(audit["asset_count"], len(expected_ids))
        self.assertEqual({asset["id"] for asset in audit["assets"]}, expected_ids)



    def test_manual_visual_asset_resolver_supports_current_and_legacy_fields(self):
        from media.story_slides import resolve_manual_visual_assets

        self.assertEqual(
            [item["id"] for item in resolve_manual_visual_assets({
                "manual_visual_assets": [{"id": "modern"}],
            })],
            ["modern"],
        )
        self.assertEqual(
            [item["id"] for item in resolve_manual_visual_assets({
                "book_manual_images": [{"id": "legacy-list"}],
            })],
            ["legacy-list"],
        )
        self.assertEqual(
            [item["id"] for item in resolve_manual_visual_assets({
                "book_manual_image": {"id": "legacy-single"},
            })],
            ["legacy-single"],
        )
        self.assertEqual(resolve_manual_visual_assets({"book_manual_image": "invalid"}), [])

    def test_manual_asset_supports_all_six_layouts_and_full_source_duration(self):
        import tempfile
        from scripts.book_deep_dive_assets import apply_manual_media_assets
        from media.story_slides import _slide_html

        positions = ["right", "left", "left_wide", "right_wide", "full_background", "full_overlay"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "assets/book_deep_dive/layout_demo"
            folder.mkdir(parents=True)
            slides = []
            entries = []
            for index, position in enumerate(positions):
                anchor = "錨點" + str(index)
                filename = "asset" + str(index) + ".jpg"
                (folder / filename).write_bytes(b"image-" + str(index).encode("ascii"))
                slides.append({"dialogue": [{"text": "這是" + anchor + "的測試段落"}]})
                entries.append({
                    "id": "asset" + str(index),
                    "file": "assets/book_deep_dive/layout_demo/" + filename,
                    "chapter": index,
                    "anchor_text": anchor,
                    "duration_seconds": 3600,
                    "position": position,
                })
            manifest = folder / "assets.json"
            manifest.write_text(json.dumps({
                "schema_version": 1, "episode_id": "layout_demo", "assets": entries,
            }), encoding="utf-8")
            package = {"episode_id": "layout_demo", "story": {"slides": slides}}
            audit = apply_manual_media_assets(package, manifest, root)
            self.assertEqual(audit["asset_count"], 6)
            for index, position in enumerate(positions):
                bound = package["story"]["slides"][index]["manual_visual_assets"][0]
                self.assertEqual(bound["position"], position)
                self.assertEqual(bound["duration_seconds"], 24)  # capped per no-repeat rule
                markup = _slide_html({
                    "big": "版型測試",
                    "lines": ["測試文字"],
                    "manual_visual_assets": [{
                        "id": "preview" + str(index),
                        "path": str(folder / ("asset" + str(index) + ".jpg")),
                        "media_type": "image",
                        "duration_seconds": 8,
                        "position": position,
                    }],
                }, [], None, "01", slide_duration=20)
                self.assertIn("story-composition--" + position, markup)

    def test_manual_visual_timeline_gate_requires_every_editor_asset(self):
        package = {"story": {"slides": [
            {"manual_visual_assets": [{"id": "cover", "duration_seconds": 8}]},
            {"manual_visual_assets": [{"id": "coinbase", "duration_seconds": 6}]},
        ]}}
        passed = book_deep_dive.audit_manual_visual_assets(package, [
            {"page": 2, "manual_visual_asset_ids": ["cover"], "manual_visual_asset_seconds": 8},
            {"page": 5, "manual_visual_asset_ids": ["coinbase"], "manual_visual_asset_seconds": 6},
        ])
        self.assertEqual(passed["status"], "passed")
        self.assertEqual(passed["expected_asset_count"], 2)
        self.assertEqual(passed["rendered_asset_count"], 2)
        self.assertEqual(passed["rendered_seconds"], 14)

        failed = book_deep_dive.audit_manual_visual_assets(package, [
            {"page": 2, "manual_visual_asset_ids": ["cover"], "manual_visual_asset_seconds": 8},
        ])
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["missing_asset_ids"], ["coinbase"])

    def test_manual_visual_timeline_gate_accepts_legacy_asset_field_names(self):
        for field, value in (
            ("book_manual_image", {"id": "legacy-single", "duration_seconds": 5}),
            ("book_manual_images", [{"id": "legacy-list", "duration_seconds": 6}]),
        ):
            with self.subTest(field=field):
                package = {"story": {"slides": [{field: value}]}}
                result = book_deep_dive.audit_manual_visual_assets(package, [{
                    "page": 1,
                    "manual_visual_asset_ids": [value["id"]] if isinstance(value, dict) else [value[0]["id"]],
                    "manual_visual_asset_seconds": 5 if isinstance(value, dict) else 6,
                }])
                self.assertEqual(result["status"], "passed")
                self.assertEqual(result["expected_asset_count"], 1)

    def test_manual_visual_timeline_gate_accepts_no_assets_as_not_configured(self):
        result = book_deep_dive.audit_manual_visual_assets({"story": {"slides": []}}, [])
        self.assertEqual(result["status"], "not_configured")
        self.assertEqual(result["expected_asset_count"], 0)

    def test_broll_quality_reports_accepted_but_unallocated_assets(self):
        result = book_deep_dive.audit_broll_quality({
            "asset_lifecycle": {
                "accepted_count": 17, "downloaded_count": 22,
                "timeline_allocated_count": 0, "final_rendered_count": 0,
                "unused_after_acceptance_count": 15,
                "render_event_count": 20, "scene_lifecycle_event_count": 9,
                "assets": [
                    {"asset_id": "selected-1", "accepted": True, "timeline_allocated_seconds": 0},
                    {"asset_id": "selected-2", "accepted": True, "timeline_allocated_seconds": 4},
                ],
            }
        })
        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["accepted_asset_count"], 17)
        self.assertEqual(result["downloaded_asset_count"], 22)
        self.assertEqual(result["timeline_allocated_asset_count"], 0)
        self.assertEqual(result["final_rendered_asset_count"], 0)
        self.assertEqual(result["accepted_but_unallocated_asset_count"], 1)
        self.assertEqual(result["accepted_but_unallocated_assets"][0]["asset_id"], "selected-1")
        self.assertEqual(result["reason"], "insufficient_rendered_broll_assets")


    def test_manual_visual_timeline_gate_requires_every_editor_asset(self):
        package = {"story": {"slides": [
            {"manual_visual_assets": [{"id": "cover", "duration_seconds": 8}]},
            {"manual_visual_assets": [{"id": "coinbase", "duration_seconds": 6}]},
        ]}}
        passed = book_deep_dive.audit_manual_visual_assets(package, [
            {"page": 2, "manual_visual_asset_ids": ["cover"], "manual_visual_asset_seconds": 8},
            {"page": 5, "manual_visual_asset_ids": ["coinbase"], "manual_visual_asset_seconds": 6},
        ])
        self.assertEqual(passed["status"], "passed")
        self.assertEqual(passed["expected_asset_count"], 2)
        self.assertEqual(passed["rendered_asset_count"], 2)
        self.assertEqual(passed["rendered_seconds"], 14)
        failed = book_deep_dive.audit_manual_visual_assets(package, [
            {"page": 2, "manual_visual_asset_ids": ["cover"], "manual_visual_asset_seconds": 8},
        ])
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["missing_asset_ids"], ["coinbase"])

    def test_manual_visual_timeline_gate_accepts_no_assets_as_not_configured(self):
        result = book_deep_dive.audit_manual_visual_assets({"story": {"slides": []}}, [])
        self.assertEqual(result["status"], "not_configured")
        self.assertEqual(result["expected_asset_count"], 0)

    def test_broll_quality_reports_accepted_but_unallocated_assets(self):
        result = book_deep_dive.audit_broll_quality({
            "asset_lifecycle": {
                "accepted_count": 17, "downloaded_count": 22,
                "timeline_allocated_count": 0, "final_rendered_count": 0,
                "unused_after_acceptance_count": 15,
                "render_event_count": 20, "scene_lifecycle_event_count": 9,
                "assets": [],
            }
        })
        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["accepted_asset_count"], 17)
        self.assertEqual(result["downloaded_asset_count"], 22)
        self.assertEqual(result["timeline_allocated_asset_count"], 0)
        self.assertEqual(result["final_rendered_asset_count"], 0)
        self.assertEqual(result["reason"], "insufficient_rendered_broll_assets")



class Ep01CuratedVisualAssetManifestTests(unittest.TestCase):
    def test_ep01_assets_are_bound_to_unique_chapter_anchors(self):
        root = Path(__file__).resolve().parents[1]
        manifest = json.loads((root / "assets/book_deep_dive/crypto_king/assets.json").read_text(encoding="utf-8"))
        script = (root / "episodes/crypto_king/BOOK_DEEP_DIVE_SCRIPT.TXT").read_text(encoding="utf-8")
        chapters = []
        current = None
        active = False
        for line in script.splitlines():
            trimmed = line.strip()
            if trimmed == "【書本簡介】":
                current = []
                chapters.append(current)
                active = True
                continue
            if re.match(r"^第[一二三四五六七八九十百零〇\d]+幕[：:].+", trimmed):
                current = []
                chapters.append(current)
                active = True
                continue
            if trimmed.startswith("【結尾】"):
                active = False
            if active:
                match = re.match(r"^主持人\s*[AB](?:（[^）]*）|\([^)]*\))?[：:]\s*(.*)$", line)
                if match and current is not None:
                    current.append(match.group(1).strip())

        self.assertEqual(manifest["episode_id"], "crypto_king")
        self.assertGreaterEqual(len(manifest["assets"]), 16)
        ids = [item["id"] for item in manifest["assets"]]
        self.assertEqual(len(ids), len(set(ids)))
        anchors = set()
        positions = {}
        for item in manifest["assets"]:
            chapter = item["chapter"]
            self.assertGreaterEqual(chapter, 0)
            self.assertLess(chapter, len(chapters))
            speech = " ".join(chapters[chapter])
            anchor = item["anchor_text"]
            self.assertIn(anchor, speech, item["id"])
            self.assertEqual(speech.count(anchor), 1, item["id"])
            key = (chapter, anchor)
            self.assertNotIn(key, anchors)
            anchors.add(key)
            position = item.get("position", "right")
            self.assertEqual(positions.setdefault(chapter, position), position)
            if item.get("media_source") == "pixabay":
                self.assertTrue(item["source_url"].startswith("https://pixabay.com/videos/"))
                self.assertEqual(item.get("license_name"), "Pixabay Content License")
                if item.get("visual_grade") == "C":
                    self.assertEqual(item.get("duration_seconds"), 6)
                    self.assertFalse(item.get("play_full_source", False))


if __name__ == "__main__":
    unittest.main()
