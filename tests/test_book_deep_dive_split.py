"""Tests for Book Deep Dive item 4: 15-20 minute target, split, EP2/EP3
resolution, publish interval, auto cover thumbnail, auto curation default."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
from scripts import book_deep_dive
from scripts.book_deep_dive_catalog import load_catalog


def _load_episode(episode_id):
    book_deep_dive.configure_episode(episode_id)
    script = book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8")
    research = book_deep_dive._read_json(book_deep_dive.RESEARCH_PATH)
    return script, research


def _assert_split_invariants(test, parts, script, research):
    _, _, _, acts, _ = book_deep_dive._parse_script(script)
    all_titles = [act["title"] for act in acts]
    seen_titles = [title for part in parts for title in part["chapters"] if title not in ("書本簡介", "上集回顧")]
    test.assertEqual(sorted(seen_titles), sorted(all_titles), "六幕必須恰好分配到各集一次")
    for part in parts:
        test.assertTrue(part["opening"], "每集都要有完整開場")
        test.assertTrue(part["closing"], "每集都要有完整收尾")
        test.assertGreaterEqual(part["estimated_minutes"], 15)
        test.assertLessEqual(part["estimated_minutes"], 25)
        test.assertTrue(part["acts"])
    test.assertEqual(parts[0]["chapters"][0], "書本簡介")
    if len(parts) > 1:
        test.assertEqual(parts[0]["title_suffix"], "上")
        test.assertEqual(parts[-1]["title_suffix"], "下")
        test.assertEqual(parts[1]["chapters"][0], "上集回顧")
        test.assertTrue(parts[1]["recap"], "下集要有上集回顧開場，不可直接從中間開始")
        # 下集第一幕不是上集的最後一幕：確認切分發生在幕與幕之間
        test.assertNotEqual(parts[1]["acts"][0]["title"], parts[0]["acts"][-1]["title"])


class BookDeepDiveSplitTests(unittest.TestCase):
    def setUp(self):
        self._original_id = book_deep_dive.EPISODE_ID

    def tearDown(self):
        book_deep_dive.configure_episode(self._original_id)

    def test_target_minutes_are_fifteen_to_twenty_for_all_episodes(self):
        for item in load_catalog()["episodes"]:
            research = json.loads(
                (ROOT / "episodes" / item["episode_id"] / "BOOK_DEEP_DIVE_RESEARCH.json").read_text(encoding="utf-8")
            )
            policy = research["editorial_policy"]
            if item["episode_id"] == "bitcoin_standard":
                # EP04 單支 35–40 分鐘旗艦特輯（方案 A，不拆集）
                self.assertEqual(policy["target_minutes_range"], [35, 40])
                self.assertEqual(policy["target_minutes"], 40)
                self.assertEqual(policy["split_at_minutes"], 40)
                continue
            self.assertEqual(policy["target_minutes_range"], [15, 20])
            if policy.get("format") == "beginner_course":
                # 新手課約 16 分鐘一堂，target 在 15-20 區間內即可
                self.assertGreaterEqual(policy["target_minutes"], 15)
                self.assertLessEqual(policy["target_minutes"], 20)
            else:
                self.assertEqual(policy["target_minutes"], 20)
            if policy.get("format") == "beginner_course":
                # 新手課一堂一集不拆（duration minimum-only、無上限）：
                # split_at 拉到 30 避免課程被拆成上/下。
                self.assertGreaterEqual(policy["split_at_minutes"], 30)
            else:
                self.assertEqual(policy["split_at_minutes"], 20)

    def test_episode_one_does_not_split(self):
        script, research = _load_episode("crypto_king")
        parts = book_deep_dive.split_book_episode(script, research)
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0]["title_suffix"], "")
        self.assertEqual(parts[0]["estimated_minutes"], 18.53)
        _assert_split_invariants(self, parts, script, research)

    def test_episode_two_splits_into_upper_and_lower_parts(self):
        script, research = _load_episode("crypto_politics")
        parts = book_deep_dive.split_book_episode(script, research)
        self.assertEqual(len(parts), 2)
        self.assertEqual([p["title_suffix"] for p in parts], ["上", "下"])
        self.assertTrue(all("(上）" in parts[0]["part_title"] or "（上）" in parts[0]["part_title"] for _ in [0]))
        self.assertIn("（下）", parts[1]["part_title"])
        _assert_split_invariants(self, parts, script, research)

    def test_episode_three_splits_into_upper_and_lower_parts(self):
        script, research = _load_episode("book-4c76b6c24fee")
        parts = book_deep_dive.split_book_episode(script, research)
        self.assertEqual(len(parts), 2)
        self.assertEqual([p["title_suffix"] for p in parts], ["上", "下"])
        _assert_split_invariants(self, parts, script, research)

    def test_split_plan_cli_reports_split_for_episode_two(self):
        script, research = _load_episode("crypto_politics")
        summaries = book_deep_dive.split_episode_parts_summary(
            book_deep_dive.split_book_episode(script, research)
        )
        self.assertEqual(len(summaries), 2)
        self.assertEqual(summaries[0]["act_count"], 3)
        self.assertEqual(summaries[1]["act_count"], 3)

    def test_prepare_records_split_plan_for_overlong_episode(self):
        book_deep_dive.configure_episode("crypto_politics")
        script = book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8")
        package_path = book_deep_dive.PACKAGE_PATH
        precheck_path = book_deep_dive.PRECHECK_PATH
        created = [path for path in (package_path, precheck_path) if not path.is_file()]
        try:
            with patch(
                "scripts.book_deep_dive_duration.prepare_duration_script",
                return_value=(script, {"status": "passed"}),
            ), patch(
                "scripts.book_deep_dive_assets.apply_manual_image_assets",
                return_value={"status": "not_configured"},
            ):
                _, report = book_deep_dive.prepare()
            self.assertTrue(report["split_required"])
            self.assertEqual(len(report["split_parts"]), 2)
            self.assertEqual(report["target_minutes"], 20)
            self.assertEqual(
                [part["title_suffix"] for part in report["split_parts"]], ["上", "下"]
            )
        finally:
            for path in created:
                path.unlink(missing_ok=True)

    def test_workflow_episode_label_resolves_episodes_one_two_and_three(self):
        cases = {
            "EP01｜加密貨幣之王": "crypto_king",
            "EP02｜比特幣從頭學": "crypto_politics",
            "EP03｜下一輪財富浪潮": "book-4c76b6c24fee",
            "EP03": "book-4c76b6c24fee",
            "crypto_politics": "crypto_politics",
            "比特幣從頭學：比特幣投資家帶你看懂華爾街怎麼解讀比特幣及未來的投資布局": "crypto_politics",
        }
        for label, expected in cases.items():
            with self.subTest(label=label):
                self.assertEqual(
                    book_deep_dive.resolve_workflow_episode_label(label)["episode_id"],
                    expected,
                )
        with self.assertRaisesRegex(ValueError, "找不到唯一"):
            book_deep_dive.resolve_workflow_episode_label("EP99｜不存在的書")

    def test_workflow_lists_episode_three_and_fifteen_to_twenty_minutes(self):
        workflow = (ROOT / ".github" / "workflows" / "book_deep_dive.yml").read_text(encoding="utf-8")
        self.assertIn("EP03｜下一輪財富浪潮", workflow)
        self.assertIn("- '15'", workflow)
        self.assertIn("- '16'", workflow)
        self.assertIn("- '20'", workflow)
        self.assertIn("- '35'", workflow)
        self.assertIn("- '40'", workflow)
        self.assertIn("default: '20'", workflow)
        self.assertNotIn("selected[2:4]", workflow)
        self.assertIn("resolve_workflow_episode_label", workflow)
        self.assertIn("publish_interval", workflow)
        self.assertIn("--check-publish-interval", workflow)
        self.assertIn("inputs.target_minutes == '40' && '2400'", workflow)
        self.assertIn("inputs.target_minutes == '35' && '2100'", workflow)

    def test_catalog_episode_three_is_ready(self):
        entry = next(
            item for item in load_catalog()["episodes"] if item["episode_id"] == "book-4c76b6c24fee"
        )
        self.assertEqual(entry["status"], "ready")
        self.assertEqual(entry["episode_number"], 3)


class BookDeepDivePublishIntervalTests(unittest.TestCase):
    def _write_log(self, path, entries):
        path.write_text(json.dumps({
            "schema_version": 1, "min_interval_days": 7, "publishes": entries,
        }), encoding="utf-8")

    def test_no_log_allows_first_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            result = book_deep_dive.check_publish_interval(
                now=datetime(2026, 12, 11, tzinfo=timezone.utc),
                log_path=Path(directory) / "missing.json",
            )
            self.assertTrue(result["allowed"])
            self.assertIsNone(result["last_published_at"])

    def test_publish_within_seven_days_is_blocked_and_after_is_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "log.json"
            self._write_log(log_path, [{
                "episode_id": "crypto_king",
                "published_at": "2026-12-08T10:00:00+00:00",
            }])
            blocked = book_deep_dive.check_publish_interval(
                now=datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc), log_path=log_path
            )
            self.assertFalse(blocked["allowed"])
            self.assertIn("3.0 天", blocked["reason"])
            self.assertIn("只存預覽", blocked["reason"])
            self.assertEqual(blocked["next_allowed_at"], "2026-12-15T10:00:00+00:00")
            allowed = book_deep_dive.check_publish_interval(
                now=datetime(2026, 12, 16, tzinfo=timezone.utc), log_path=log_path
            )
            self.assertTrue(allowed["allowed"])

    def test_record_publish_appends_without_touching_history_db(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "log.json"
            entry = book_deep_dive.record_publish(
                "crypto_politics",
                {"video_id": "vid123"},
                now=datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc),
                log_path=log_path,
            )
            self.assertEqual(entry["episode_id"], "crypto_politics")
            self.assertEqual(entry["published_at"], "2026-12-11T12:00:00+00:00")
            log = json.loads(log_path.read_text(encoding="utf-8"))
            self.assertEqual(len(log["publishes"]), 1)
            self.assertEqual(log["min_interval_days"], 7)
            blocked = book_deep_dive.check_publish_interval(
                now=datetime(2026, 12, 12, tzinfo=timezone.utc), log_path=log_path
            )
            self.assertFalse(blocked["allowed"])

    def test_publish_log_file_exists_in_repo(self):
        log = book_deep_dive.load_publish_log()
        self.assertEqual(log["schema_version"], 1)
        self.assertEqual(log["min_interval_days"], 7)
        self.assertIsInstance(log["publishes"], list)


class BookDeepDiveThumbnailAndCurationTests(unittest.TestCase):
    def test_unchecked_book_cover_is_used_as_thumbnail_automatically(self):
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
                # 注意：沒有任何素材勾選 use_as_thumbnail
                "assets": [{
                    "id": "book_cover",
                    "type": "book_cover",
                    "media_type": "image",
                    "file": f"assets/book_deep_dive/{episode_id}/cover.jpg",
                }],
            }), encoding="utf-8")
            output = root / "output"
            output.mkdir()
            Image.new("RGB", (1280, 720), (20, 30, 50)).save(output / "book_deep_dive_thumb.jpg")
            research = root / "research.json"
            research.write_text(json.dumps({
                "book": {"title_zh": "測試書名", "title_original": "Test", "author": "作者"}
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
            self.assertTrue(audit["auto_selected_from_book_cover"])
            self.assertEqual(audit["layout"], "title_left_cover_right")

    def test_auto_curation_is_enabled_by_default(self):
        from scripts import book_deep_dive_asset_curation as curation

        self.assertTrue(curation.AUTO_CURATE_DEFAULT)
        self.assertEqual(curation.AUTO_CURATE_DEFAULT_MODE, "missing_only")
        import inspect

        self.assertIn("AUTO_CURATE_DEFAULT_MODE", inspect.getsource(curation.curate_episode))

    def test_editor_defaults_auto_curate_on_and_auto_thumbnail(self):
        html = (ROOT / "docs" / "book-deep-dive-editor" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="autoCurateOnLoad"', html)
        self.assertIn('type="checkbox" checked', html)
        self.assertIn("AUTO_CURATE_ON_LOAD_DEFAULT=true", html)
        self.assertIn("maybeAutoCurateOnLoad()", html)
        self.assertIn("autoThumbnail", html)
        self.assertIn('type==="book_cover"', html)
        self.assertIn("EP01／EP02／EP03", html)


if __name__ == "__main__":
    unittest.main()
