import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import book_deep_dive_asset_curation as curation


class BookDeepDiveAssetCurationTests(unittest.TestCase):
    def test_generates_one_visual_plan_record_per_narration_paragraph(self):
        opening = [{"role": "男", "text": "開場段落"}]
        intro = [{"role": "男", "text": "書本簡介段落 " + str(i)} for i in range(4)]
        closing = [{"role": "女", "text": "結尾段落 " + str(i)} for i in range(2)]
        acts = [{"title": "第" + str(i) + "幕：測試", "dialogue": [
            {"role": "男", "text": "比特幣段落 " + str(i)},
            {"role": "女", "text": "區塊鏈段落 " + str(i)},
        ]} for i in range(1, 7)]
        with patch.object(curation, "_parse_script", return_value=(opening, intro, closing, acts, "測試")):
            plan = curation._generate_plan("demo", "script", "a" * 64)
        self.assertEqual(len(plan["records"]), 19)
        self.assertEqual(plan["records"][0]["chapter"], 0)
        self.assertEqual(plan["records"][0]["chapter_title"], "開場")
        self.assertEqual(plan["records"][1]["chapter"], 1)
        self.assertEqual(plan["records"][1]["chapter_title"], "書本簡介")
        self.assertEqual(plan["records"][-1]["chapter"], 8)
        self.assertEqual(plan["records"][-1]["chapter_title"], "結尾")
        self.assertTrue(all(item["anchor_text"] for item in plan["records"]))

    def test_existing_human_assets_are_not_marked_auto_or_replaced(self):
        entry = {"chapter": 1, "anchor_text": "human anchor", "asset_origin": "human"}
        plan = {"chapter": 1, "anchor_text": "human anchor"}
        self.assertTrue(curation._paragraph_is_assigned(entry, plan))
        self.assertFalse(entry.get("auto_generated", False))

    def test_existing_asset_anchor_matches_after_chapter_index_shift(self):
        entry = {"chapter": 0, "anchor_text": "這是一段既有口播旁白。"}
        current_plan = {"chapter": 1, "anchor_text": "這是一段既有口播旁白。"}
        self.assertTrue(curation._paragraph_is_assigned(entry, current_plan))

    def test_episode_metadata_lookup_uses_catalog_episodes_and_episode_id(self):
        with patch.object(curation, "load_catalog", return_value={
            "schema_version": 1,
            "episodes": [
                {"episode_id": "book-4c76b6c24fee", "title_zh": "EP03"},
                {"episode_id": "crypto_king", "title_zh": "EP01"},
            ],
        }):
            metadata = curation._find_episode_meta("book-4c76b6c24fee")
        self.assertEqual(metadata["title_zh"], "EP03")

    def test_episode_metadata_lookup_keeps_legacy_list_compatibility(self):
        with patch.object(curation, "load_catalog", return_value=[
            {"id": "legacy", "title_zh": "Legacy"}
        ]):
            metadata = curation._find_episode_meta("legacy")
        self.assertEqual(metadata["title_zh"], "Legacy")

    def test_missing_only_and_refresh_auto_are_explicit_modes(self):
        with self.assertRaises(ValueError):
            curation.curate_episode("demo", "overwrite_everything")

    def test_plan_merge_keeps_generated_id_when_paragraph_shifts(self):
        # Run 48839999332 回歸：腳本插入段落後，舊段落位移一位；合併時
        # merged = {**generated, **old} 讓舊 id 蓋掉新 id，計畫檔出現兩個
        # demo_c0_p05（pidx 5 與 6），下游 manifest 跟著重複、製片硬失敗。
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            episode_dir = root / "episodes" / "demo"
            episode_dir.mkdir(parents=True)
            (episode_dir / "BOOK_DEEP_DIVE_SCRIPT.TXT").write_text(
                "測試腳本", encoding="utf-8"
            )
            asset_dir = root / "assets" / "book_deep_dive" / "demo"
            asset_dir.mkdir(parents=True)
            (asset_dir / "paragraph_visual_plan.json").write_text(json.dumps({
                "schema_version": 1, "episode_id": "demo", "records": [
                    {"id": "demo_c0_p05", "episode_id": "demo", "chapter": 0,
                     "paragraph_index": 5, "anchor_text": "舊段落五",
                     "narration_text": "舊段落五", "chapter_title": "開場",
                     "host": "A", "existing_asset_ids": ["demo_c0_p05"],
                     "asset_status": "acquired_and_approved"},
                ],
            }), encoding="utf-8")
            fake_plan = {"records": [
                {"id": "demo_c0_p05", "episode_id": "demo", "chapter": 0,
                 "paragraph_index": 5, "anchor_text": "新段落五",
                 "narration_text": "新段落五", "chapter_title": "開場", "host": "A"},
                {"id": "demo_c0_p06", "episode_id": "demo", "chapter": 0,
                 "paragraph_index": 6, "anchor_text": "舊段落五",
                 "narration_text": "舊段落五", "chapter_title": "開場", "host": "A"},
            ]}
            with patch.object(curation, "ROOT", root), \
                 patch.object(curation, "configure_episode", lambda episode_id: None), \
                 patch.object(curation, "_find_episode_meta", return_value={}), \
                 patch.object(curation, "_generate_plan", return_value=fake_plan), \
                 patch.object(curation, "_collect_episode_wiki_entities", return_value={"collected": []}), \
                 patch.object(curation, "_collect_episode_pixabay", return_value={"collected": []}), \
                 patch.object(curation, "_collect_episode_commons", return_value={"collected": []}), \
                 patch.object(curation, "_find_candidate", return_value=None):
                result = curation.curate_episode("demo", "missing_only")
            self.assertEqual(result["paragraph_count"], 2)
            saved = json.loads(
                (asset_dir / "paragraph_visual_plan.json").read_text(encoding="utf-8")
            )
            ids = [item["id"] for item in saved["records"]]
            self.assertEqual(ids, ["demo_c0_p05", "demo_c0_p06"])
            shifted = saved["records"][1]
            self.assertEqual(shifted["paragraph_index"], 6)
            self.assertEqual(shifted["anchor_text"], "舊段落五")

    def test_recurated_paragraph_renames_shifted_auto_entry_instead_of_duplicating_id(self):
        # Run 48839999332 回歸：舊自動素材 demo_c0_p05 的錨點仍對得上
        # 位移後的段落（pidx 6），新策展又為 pidx 5 產生同一 id 的新筆；
        # 舊筆應沿目前座標改名為 demo_c0_p06，而不是兩個 demo_c0_p05。
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            episode_dir = root / "episodes" / "demo"
            episode_dir.mkdir(parents=True)
            (episode_dir / "BOOK_DEEP_DIVE_SCRIPT.TXT").write_text(
                "測試腳本", encoding="utf-8"
            )
            asset_dir = root / "assets" / "book_deep_dive" / "demo"
            asset_dir.mkdir(parents=True)
            (asset_dir / "assets.json").write_text(json.dumps({
                "schema_version": 1, "episode_id": "demo", "assets": [
                    {"id": "demo_c0_p05", "library_asset_key": "c" * 32,
                     "chapter": 0, "paragraph_index": 6,
                     "anchor_text": "段落六原文", "duration_seconds": 8,
                     "auto_generated": True, "asset_origin": "ai_auto"},
                ],
            }), encoding="utf-8")
            fake_plan = {"records": [
                {"id": "demo_c0_p05", "episode_id": "demo", "chapter": 0,
                 "paragraph_index": 5, "anchor_text": "新段落五",
                 "narration_text": "新段落五", "chapter_title": "開場", "host": "A"},
                {"id": "demo_c0_p06", "episode_id": "demo", "chapter": 0,
                 "paragraph_index": 6, "anchor_text": "段落六原文",
                 "narration_text": "段落六原文", "chapter_title": "開場", "host": "A"},
            ]}
            candidate = {"asset_key": "d" * 32, "media_type": "video",
                         "duration_seconds": 8, "provider": "Pixabay",
                         "title": "Bitcoin", "creator": "creator",
                         "source_id": "pixabay:1", "license": "Pixabay",
                         "license_url": "https://pixabay.com/",
                         "license_status": "commercial_allowed_with_restrictions",
                         "search_query": "bitcoin", "tags": ["bitcoin"],
                         "relative_path": "README.md"}
            # 舊筆的 library 檔案必須真的存在，否則會被「快取過期」
            # 清理移除、測不到改名路徑（available_library_keys 檢查）。
            (root / "library_file.png").write_bytes(b"png")
            with patch.object(curation, "ROOT", root), \
                 patch.object(curation.media_asset_library, "ROOT", str(root)), \
                 patch.object(curation, "configure_episode", lambda episode_id: None), \
                 patch.object(curation, "_find_episode_meta", return_value={}), \
                 patch.object(curation, "_generate_plan", return_value=fake_plan), \
                 patch.object(curation, "_collect_episode_wiki_entities", return_value={"collected": []}), \
                 patch.object(curation, "_collect_episode_pixabay", return_value={"collected": []}), \
                 patch.object(curation, "_collect_episode_commons", return_value={"collected": []}), \
                 patch.object(curation, "_find_candidate", return_value=(candidate, {"score": 0.9})), \
                 patch.object(curation.media_asset_library, "_read_records",
                              return_value=[{"asset_key": "c" * 32,
                                             "relative_path": "library_file.png"}]), \
                 patch.object(curation.media_asset_library, "mark_asset_used", lambda record: None), \
                 patch.object(curation.media_asset_library, "library_stats", return_value={}):
                result = curation.curate_episode("demo", "missing_only")
            self.assertEqual(result["new_count"], 1)
            saved = json.loads(
                (asset_dir / "assets.json").read_text(encoding="utf-8")
            )
            ids = [item["id"] for item in saved["assets"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(sorted(ids), ["demo_c0_p05", "demo_c0_p06"])
            renamed = next(item for item in saved["assets"] if item["id"] == "demo_c0_p06")
            self.assertEqual(renamed["anchor_text"], "段落六原文")
            self.assertEqual(renamed["library_asset_key"], "c" * 32)
            fresh = next(item for item in saved["assets"] if item["id"] == "demo_c0_p05")
            self.assertEqual(fresh["anchor_text"], "新段落五")
            self.assertEqual(fresh["library_asset_key"], "d" * 32)

    def test_first_curation_without_existing_visual_plan_does_not_crash(self):
        # Run 48801332949 回歸：EP04 首次策展時
        # assets/book_deep_dive/demo/paragraph_visual_plan.json 尚未存在，
        # existing_plan 為 {}，.get("records") 回傳 None，舊程式直接對
        # None 做 dict comprehension 而以 TypeError 失敗。
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            episode_dir = root / "episodes" / "demo"
            episode_dir.mkdir(parents=True)
            (episode_dir / "BOOK_DEEP_DIVE_SCRIPT.TXT").write_text(
                "測試腳本", encoding="utf-8"
            )
            fake_plan = {"records": [
                {"id": "demo_c0_p01", "episode_id": "demo", "chapter": 0,
                 "paragraph_index": 1,
                 "anchor_text": "開場段落", "narration_text": "開場段落",
                 "chapter_title": "開場", "host": "A"},
                {"id": "demo_c8_p01", "episode_id": "demo", "chapter": 8,
                 "paragraph_index": 1,
                 "anchor_text": "結尾段落", "narration_text": "結尾段落",
                 "chapter_title": "結尾", "host": "B"},
            ]}
            with patch.object(curation, "ROOT", root), \
                 patch.object(curation, "configure_episode", lambda episode_id: None), \
                 patch.object(curation, "_find_episode_meta", return_value={}), \
                 patch.object(curation, "_generate_plan", return_value=fake_plan), \
                 patch.object(curation, "_collect_episode_wiki_entities", return_value={"collected": []}), \
                 patch.object(curation, "_collect_episode_pixabay", return_value={"collected": []}), \
                 patch.object(curation, "_collect_episode_commons", return_value={"collected": []}), \
                 patch.object(curation, "_find_candidate", return_value=None):
                result = curation.curate_episode("demo", "missing_only")
            self.assertEqual(result["paragraph_count"], 2)
            self.assertEqual(result["missing_count"], 2)
            saved = json.loads(
                (root / "assets" / "book_deep_dive" / "demo"
                 / "paragraph_visual_plan.json").read_text(encoding="utf-8")
            )
            self.assertEqual(len(saved["records"]), 2)


class CurationScreenEditorRuleTests(unittest.TestCase):
    """_screen follows the asset editor: keyword score decides, CLIP vetoes."""

    def _record(self, directory, title, tags, license_status="commercial_allowed_with_restrictions"):
        import os

        path = os.path.join(directory, "shot.jpg")
        with open(path, "wb") as handle:
            handle.write(b"fake-image")
        return {
            "asset_key": "shot1",
            "media_type": "image",
            "path": path,
            "title": title,
            "tags": tags,
            "search_query": title,
            "creator": "photographer",
            "license_status": license_status,
        }

    def test_keyword_match_with_mediocre_clip_is_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            record = self._record(directory, "financial market chart", "stock market trading")
            with patch.object(curation, "score_image_relevance", return_value={
                "available": True, "accepted": False, "score": 0.18,
                "reason": "visual_similarity_below_threshold",
            }):
                evidence = curation._screen(record, "financial market chart")
            self.assertIsNotNone(evidence)
            self.assertEqual(evidence["editor_keyword"]["score"], 7)

    def test_keyword_match_with_clip_below_veto_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            record = self._record(directory, "bitcoin mining rig", "bitcoin mining rig")
            with patch.object(curation, "score_image_relevance", return_value={
                "available": True, "accepted": False, "score": 0.05,
                "reason": "visual_similarity_below_threshold",
            }):
                self.assertIsNone(curation._screen(record, "bitcoin mining rigs"))

    def test_no_keyword_match_is_rejected_even_with_high_clip(self):
        with tempfile.TemporaryDirectory() as directory:
            record = self._record(directory, "tropical beach sunset", "ocean waves")
            with patch.object(curation, "score_image_relevance", return_value={
                "available": True, "accepted": True, "score": 0.28,
                "reason": "visual_match",
            }):
                self.assertIsNone(curation._screen(record, "bitcoin mining"))

    def test_unlicensed_record_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            record = self._record(
                directory, "financial market chart", "stock market",
                license_status="review_required",
            )
            with patch.object(curation, "score_image_relevance", return_value={
                "available": True, "accepted": True, "score": 0.28,
                "reason": "visual_match",
            }):
                self.assertIsNone(curation._screen(record, "financial market chart"))


if __name__ == "__main__":
    unittest.main()
