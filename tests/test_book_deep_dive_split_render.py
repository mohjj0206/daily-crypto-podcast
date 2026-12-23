"""Tests for Book Deep Dive item 1 (true split render/publish) and item 2
(EP02 upper-part dialogue-level trim to under 20 minutes)."""
import json
import math
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
from scripts import book_deep_dive


def _load_episode(episode_id):
    book_deep_dive.configure_episode(episode_id)
    script = book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8")
    research = book_deep_dive._read_json(book_deep_dive.RESEARCH_PATH)
    return script, research


def _trimmed_parts(episode_id):
    script, research = _load_episode(episode_id)
    return book_deep_dive.apply_split_trim(
        book_deep_dive.split_book_episode(script, research), research
    )


class DialogueTrimTests(unittest.TestCase):
    def setUp(self):
        self._original_id = book_deep_dive.EPISODE_ID

    def tearDown(self):
        book_deep_dive.configure_episode(self._original_id)

    def test_ep02_upper_part_trims_to_under_twenty_minutes(self):
        parts = _trimmed_parts("crypto_politics")
        upper = parts[0]
        self.assertEqual(upper["title_suffix"], "上")
        self.assertLessEqual(upper["estimated_minutes"], 20)
        self.assertGreaterEqual(upper["estimated_minutes"], 15)
        self.assertFalse(upper["needs_manual_review"])
        self.assertGreater(len(upper["trimmed_dialogue"]), 0)
        self.assertGreater(upper["trimmed_chars"], 0)
        # 每幕仍保留足夠對白與字元，六幕完整
        self.assertEqual(len(upper["acts"]), 3)
        for act in upper["acts"]:
            self.assertGreaterEqual(len(act["dialogue"]), 6)
            self.assertGreaterEqual(
                sum(len(turn["text"]) for turn in act["dialogue"]), 800
            )

    def test_ep02_trim_removes_only_whole_non_fact_turns(self):
        script, research = _load_episode("crypto_politics")
        original = book_deep_dive.split_book_episode(script, research)[0]
        original_texts = {
            turn["text"]
            for act in original["acts"]
            for turn in act["dialogue"]
        }
        trimmed = book_deep_dive.apply_split_trim(
            book_deep_dive.split_book_episode(script, research), research
        )[0]
        remaining_texts = {
            turn["text"]
            for act in trimmed["acts"]
            for turn in act["dialogue"]
        }
        for removed in trimmed["trimmed_dialogue"]:
            # 整段刪除：被刪的文字在原稿中完整出現，且不在剩餘口播中
            self.assertIn(removed["text"], original_texts)
            self.assertNotIn(removed["text"], remaining_texts)
            # 沒有來源事實標記：不是關鍵論證
            self.assertFalse(
                book_deep_dive._is_sourced_fact_turn(removed["text"]),
                f"關鍵論證不應被刪：{removed['text'][:40]}",
            )
            # 沒有切斷句子中間：被刪文字不以逗號、頓號收尾
            self.assertFalse(removed["text"].rstrip().endswith(("，", "、", "：")))

    def test_ep02_trim_keeps_claim_keywords_present(self):
        script, research = _load_episode("crypto_politics")
        trimmed = book_deep_dive.apply_split_trim(
            book_deep_dive.split_book_episode(script, research), research
        )
        all_text = " ".join(
            turn["text"]
            for part in trimmed
            for act in part["acts"]
            for turn in act["dialogue"]
        )
        for keyword in ("布列敦", "二千一百萬", "Shor", "NIST", "Google Quantum",
                        "ETF", "期貨", "去中心化"):
            self.assertIn(keyword, all_text, f"裁切後遺失關鍵論證詞：{keyword}")

    def test_all_critical_part_keeps_original_length_and_flags_review(self):
        base_turns = [
            {"role": "男", "text": "NIST 於 2024 年核准 FIPS 203 標準，這段論證有來源。"},
            {"role": "女", "text": "Google Quantum AI 在 2026 年發表 secp256k1 估算，這段論證有來源。"},
            {"role": "男", "text": "Reuters 於 2026-12-03 報導市場波動，這段論證有來源。"},
            {"role": "女", "text": "ETF 與期貨的權利不同，這段論證有來源，供給上限二千一百萬。"},
            {"role": "男", "text": "商業周刊於 2026-02-09 出版，這段論證有來源。"},
            {"role": "女", "text": "Wiley 英文版 ISBN 9781394286645，這段論證有來源。"},
        ]
        part = {
            "part_number": 1, "total_parts": 1, "title_suffix": "",
            "part_title": "測試集", "episode_id": "crypto_king",
            "opening": [{"role": "男", "text": "開場"}],
            "book_intro": [{"role": "女", "text": "簡介"}],
            "recap": [],
            "acts": [{"title": "第一幕：測試", "dialogue": base_turns * 40}],
            "closing": [{"role": "男", "text": "結尾"}],
            "chapters": ["書本簡介", "第一幕：測試"],
            "spoken_chars": 0, "estimated_minutes": 0,
            "trimmed_dialogue": [], "trimmed_chars": 0,
            "needs_manual_review": False, "trim_reason": "",
        }
        part["spoken_chars"] = sum(
            len(turn["text"])
            for section in (part["opening"], part["book_intro"], part["closing"])
            for turn in section
        ) + sum(len(turn["text"]) for act in part["acts"] for turn in act["dialogue"])
        part["estimated_minutes"] = book_deep_dive.estimate_part_minutes(part["spoken_chars"])
        self.assertGreater(part["estimated_minutes"], 20)
        trimmed = book_deep_dive.trim_part_to_minutes(part)
        self.assertTrue(trimmed["needs_manual_review"])
        self.assertEqual(trimmed["spoken_chars"], part["spoken_chars"])
        self.assertEqual(trimmed["trimmed_dialogue"], [])
        self.assertIn("人工確認", trimmed["trim_reason"])

    def test_under_target_part_is_unchanged(self):
        parts = _trimmed_parts("crypto_king")
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0]["estimated_minutes"], 18.53)
        self.assertEqual(parts[0]["trimmed_dialogue"], [])
        self.assertFalse(parts[0]["needs_manual_review"])

    def test_ep03_lower_part_still_over_twenty_is_flagged_not_forced(self):
        parts = _trimmed_parts("book-4c76b6c24fee")
        lower = parts[1]
        self.assertEqual(lower["title_suffix"], "下")
        self.assertGreater(lower["estimated_minutes"], 20)
        self.assertTrue(lower["needs_manual_review"])
        self.assertIn("人工確認", lower["trim_reason"])
        # 保留原長度：與未裁切的拆集結果相同
        script, research = _load_episode("book-4c76b6c24fee")
        original = book_deep_dive.split_book_episode(script, research)[1]
        self.assertEqual(lower["spoken_chars"], original["spoken_chars"])


class SplitPartPackageTests(unittest.TestCase):
    def setUp(self):
        self._original_id = book_deep_dive.EPISODE_ID

    def tearDown(self):
        book_deep_dive.configure_episode(self._original_id)

    def test_part_package_has_own_title_chapters_and_slides(self):
        script, research = _load_episode("crypto_politics")
        parts = book_deep_dive.apply_split_trim(
            book_deep_dive.split_book_episode(script, research), research
        )
        for part in parts:
            package = book_deep_dive.build_part_package(part, research, episode_number=2)
            story = package["story"]
            self.assertIn("（上）" if part["part_number"] == 1 else "（下）", story["yt_title"])
            self.assertEqual(package["part_number"], part["part_number"])
            self.assertEqual(package["part_title"], part["part_title"])
            # 投影片只含該部分章節：簡介／回顧＋該部分各幕
            self.assertEqual(len(story["slides"]), 1 + len(part["acts"]))
            slide_titles = [slide["chapter_title"] for slide in story["slides"]]
            self.assertEqual(slide_titles[0], "書本簡介" if part["part_number"] == 1 else "上集回顧")
            self.assertTrue(story["opening"])
            self.assertTrue(story["closing"])

    def test_part_script_text_contains_only_its_own_acts(self):
        script, research = _load_episode("crypto_politics")
        parts = book_deep_dive.apply_split_trim(
            book_deep_dive.split_book_episode(script, research), research
        )
        upper_text = book_deep_dive.build_part_script_text(parts[0])
        lower_text = book_deep_dive.build_part_script_text(parts[1])
        # 以「幕標題行」判斷（上集收尾會預告下一集從第四幕開始，那是預告不是本集的幕）
        upper_headings = [line for line in upper_text.splitlines() if re.match(r"^第[一二三四五六]幕：", line)]
        lower_headings = [line for line in lower_text.splitlines() if re.match(r"^第[一二三四五六]幕：", line)]
        self.assertEqual(len(upper_headings), 3)
        self.assertTrue(upper_headings[0].startswith("第一幕"))
        self.assertTrue(upper_headings[2].startswith("第三幕"))
        self.assertEqual(len(lower_headings), 3)
        self.assertTrue(lower_headings[0].startswith("第四幕"))
        self.assertIn("（上）", upper_text)
        self.assertIn("（下）", lower_text)


class SplitRenderTests(unittest.TestCase):
    def setUp(self):
        self._original_id = book_deep_dive.EPISODE_ID

    def tearDown(self):
        book_deep_dive.configure_episode(self._original_id)

    def test_render_loops_split_parts_with_own_output_dirs(self):
        book_deep_dive.configure_episode("crypto_politics")
        base_output = book_deep_dive.OUTPUT_DIR
        created = [
            path for path in (book_deep_dive.PACKAGE_PATH, book_deep_dive.PRECHECK_PATH)
            if not path.is_file()
        ]
        def fake_render_single(report, min_chars=None):
            output = book_deep_dive.OUTPUT_DIR
            output.mkdir(parents=True, exist_ok=True)
            return {
                "status": "passed",
                "duration_minutes": 19.0,
                "video_file": "book_deep_dive_main.mp4",
                "subtitle_file": "book_deep_dive_subs.ass",
            }

        with patch(
            "scripts.book_deep_dive_duration.prepare_duration_script",
            return_value=(book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8"), {"status": "passed"}),
        ), patch(
            "scripts.book_deep_dive_assets.apply_manual_image_assets",
            return_value={"status": "not_configured"},
        ), patch.object(book_deep_dive, "_render_single_part", side_effect=fake_render_single):
            result = book_deep_dive.render()
        self.assertTrue(result["split_required"])
        self.assertEqual(len(result["parts"]), 2)
        self.assertIn("（上）", result["parts"][0]["part_title"])
        self.assertIn("（下）", result["parts"][1]["part_title"])
        self.assertEqual(result["parts"][0]["output_dir"], "book_deep_dive_output/crypto_politics/part-1")
        self.assertEqual(result["parts"][1]["output_dir"], "book_deep_dive_output/crypto_politics/part-2")
        for part in result["parts"]:
            manifest_path = Path(part["output_dir"]) / "BOOK_DEEP_DIVE_PART_MANIFEST.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["part_title"], part["part_title"])
            self.assertEqual(manifest["chapters"], part["chapters"])
        # 渲染後模組全域還原為全集目錄
        self.assertEqual(book_deep_dive.OUTPUT_DIR, base_output)
        # 清掉測試產生的輸出目錄與 preflight 檔案
        import shutil
        shutil.rmtree(base_output, ignore_errors=True)
        for path in created:
            path.unlink(missing_ok=True)

    def test_ep04_split_parts_each_carry_channel_stance(self):
        # Run 48801013534 回歸：EP04（上）預製片缺少頻道對比特幣長期價值的
        # 立場表述，被 validate_channel_stance 擋下。開場的立場段落隨上集、
        # 結語的立場段落隨下集，兩集各自都要通過同一檢查。
        from scripts.prebuilt_story import validate_channel_stance
        book_deep_dive.configure_episode("bitcoin_standard")
        script, research = _load_episode("bitcoin_standard")
        parts = _trimmed_parts("bitcoin_standard")
        # EP04 單支 35–40 分鐘不拆集：全集一份，立場檢查照跑
        self.assertEqual(len(parts), 1)
        for part in parts:
            part_text = book_deep_dive.build_part_script_text(part)
            # _parse_script 要求全集 6 幕，不適用於單集文字；改以章節標題
            # 直接切出開場／結尾／各幕對白，再跑同一立場檢查。
            sections: dict[str, list[dict]] = {}
            current = None
            for line in part_text.splitlines():
                heading = re.match(r"^【(.+)】$", line.strip())
                if heading:
                    current = heading.group(1)
                    sections.setdefault(current, [])
                    continue
                turn = re.match(r"^主持人[AB]：(.+)$", line.strip())
                if turn and current is not None:
                    sections[current].append({"role": "男", "text": turn.group(1)})
            slides = [
                {"dialogue": turns}
                for title, turns in sections.items()
                # （下）的開場是【上集回顧】，與【開場】同屬開場口播，不列為投影片
                if title not in ("開場", "上集回顧", "書本簡介", "結尾", "研究來源與資料使用說明")
            ]
            story = {
                "topic_title": part["part_title"],
                "opening": sections.get("開場", []) + sections.get("上集回顧", []),
                "closing": sections.get("結尾", []),
                "slides": slides,
            }
            validate_channel_stance(story)  # 不應拋出 ValueError

    def test_ep04_split_parts_each_pass_prebuilt_banter_check(self):
        # Run 48806394358 回歸：EP04 拆集後（上）（下）各只有 1 組雙主持人
        # 接梗互動，被 load_prebuilt_story 的 banter 門檻（至少 2 組）擋下。
        # 開場加了本汪／本喵接梗、結語加了本喵提醒後，兩集各自都要通過
        # 與 Actions 渲染完全相同的驗證（含章節覆蓋與按佔比拆分的口播下限）。
        from scripts.prebuilt_story import _mascot_banter_metrics, load_prebuilt_story
        from scripts.story_research import _extract_source_sections
        from scripts.story_schema import _normalize_story

        book_deep_dive.configure_episode("bitcoin_standard")
        script, research = _load_episode("bitcoin_standard")
        parts = _trimmed_parts("bitcoin_standard")
        self.assertEqual(len(parts), 1)
        full_minimum = int(
            book_deep_dive._shared_renderer_contract(research)[
                "MINI_STORY_TARGET_SMALL_MIN_CHARS"
            ]
        )
        total_spoken = sum(int(part["spoken_chars"]) for part in parts)
        for part in parts:
            package = book_deep_dive.build_part_package(part, research, episode_number=4)
            metrics = _mascot_banter_metrics(package["story"])
            self.assertGreaterEqual(
                metrics["banter_exchange_count"], 2,
                f"{part['part_title']} 接梗互動不足：{metrics}",
            )
            part_text = book_deep_dive.build_part_script_text(part)
            part_min_chars = max(
                500,
                math.ceil(full_minimum * int(part["spoken_chars"]) / total_spoken),
            )
            with tempfile.TemporaryDirectory() as directory:
                source_path = Path(directory) / "CHATGPT.TXT"
                package_path = Path(directory) / "BOOK_DEEP_DIVE.json"
                source_path.write_text(part_text, encoding="utf-8")
                package_path.write_text(
                    json.dumps(package, ensure_ascii=False), encoding="utf-8"
                )
                _normalized, audit = load_prebuilt_story(
                    part_text,
                    str(source_path),
                    str(package_path),
                    {},
                    _extract_source_sections(part_text),
                    part_min_chars,
                    # EP04 單支全集口播約 13k 字，上限比照 renderer 合約無上限
                    100000,
                    _normalize_story,
                )
                self.assertEqual(audit["slide_count"], 1 + len(part["acts"]))

    def test_lower_part_script_declares_recap_section(self):
        # Run 48806394358 之後的潛在失敗：（下）的回顧投影片標記
        # source_sections「上集回顧」，但原稿文字沒有該章節，章節驗證
        # 會先擋下。拆集（下）的 part script 必須以【上集回顧】開場，
        # 且章節萃取要把它列為原稿章節。
        from scripts.story_research import _extract_source_sections

        # EP04 已改單支不拆；拆集回顧章節改以仍拆集的 EP02 驗證
        book_deep_dive.configure_episode("crypto_politics")
        script, research = _load_episode("crypto_politics")
        parts = _trimmed_parts("crypto_politics")
        self.assertEqual(len(parts), 2)
        lower_text = book_deep_dive.build_part_script_text(parts[1])
        self.assertIn("【上集回顧】", lower_text)
        sections = _extract_source_sections(lower_text)
        self.assertEqual(sections[0], "上集回顧")
        package = book_deep_dive.build_part_package(parts[1], research, episode_number=2)
        self.assertEqual(
            package["story"]["slides"][0]["source_sections"], ["上集回顧"]
        )

    def test_render_passes_scaled_min_chars_to_split_parts(self):
        # Run 48797994171 回歸：EP04（上）口播約 6,744 字，被全集 12,000 字
        # 下限擋下。拆集時每部分應拿到按口播佔比拆分的下限，而非全集下限。
        book_deep_dive.configure_episode("bitcoin_standard")
        script, research = _load_episode("bitcoin_standard")
        parts = _trimmed_parts("bitcoin_standard")
        # EP04 單支：下限就是全集下限，不再按拆集佔比縮小
        self.assertEqual(len(parts), 1)
        full_minimum = int(
            book_deep_dive._shared_renderer_contract(research)[
                "MINI_STORY_TARGET_SMALL_MIN_CHARS"
            ]
        )
        self.assertEqual(full_minimum, int(research["editorial_policy"]["narration_target_chars"]["min"]))
        total_spoken = sum(int(part["spoken_chars"]) for part in parts)
        for part in parts:
            scaled = max(
                500,
                math.ceil(full_minimum * int(part["spoken_chars"]) / total_spoken),
            )
            self.assertLess(scaled, int(part["spoken_chars"]),
                            f"{part['part_title']} 的拆分下限 {scaled} 仍高於實際口播")
        # override 本身：合約接受拆分後的下限，且不改其他欄位
        contract = book_deep_dive._shared_renderer_contract(research, min_chars=6000)
        self.assertEqual(contract["MINI_STORY_TARGET_SMALL_MIN_CHARS"], "6000")
        self.assertEqual(contract["MINI_STORY_TARGET_SMALL_MAX_CHARS"], "100000")

    def test_render_passes_scaled_min_chars_per_part(self):
        book_deep_dive.configure_episode("crypto_politics")
        base_output = book_deep_dive.OUTPUT_DIR
        created = [
            path for path in (book_deep_dive.PACKAGE_PATH, book_deep_dive.PRECHECK_PATH)
            if not path.is_file()
        ]
        seen_min_chars = []

        def fake_render_single(report, min_chars=None):
            seen_min_chars.append(min_chars)
            book_deep_dive.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            return {
                "status": "passed", "duration_minutes": 19.0,
                "video_file": "book_deep_dive_main.mp4",
                "subtitle_file": "book_deep_dive_subs.ass",
            }

        with patch(
            "scripts.book_deep_dive_duration.prepare_duration_script",
            return_value=(book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8"), {"status": "passed"}),
        ), patch(
            "scripts.book_deep_dive_assets.apply_manual_image_assets",
            return_value={"status": "not_configured"},
        ), patch.object(book_deep_dive, "_render_single_part", side_effect=fake_render_single):
            result = book_deep_dive.render()
        self.assertEqual(len(seen_min_chars), 2)
        # EP02 全集下限 13,000 字：兩部分拿到的下限都應小於全集下限，
        # 且合計約等於全集下限（按口播佔比拆分）
        self.assertTrue(all(500 <= value < 13000 for value in seen_min_chars))
        self.assertAlmostEqual(sum(seen_min_chars), 13000, delta=1)
        import shutil
        shutil.rmtree(base_output, ignore_errors=True)
        for path in created:
            path.unlink(missing_ok=True)

    def test_render_single_part_episode_writes_one_manifest(self):
        book_deep_dive.configure_episode("crypto_king")
        base_output = book_deep_dive.OUTPUT_DIR
        created = [
            path for path in (book_deep_dive.PACKAGE_PATH, book_deep_dive.PRECHECK_PATH)
            if not path.is_file()
        ]
        def fake_render_single(report, min_chars=None):
            book_deep_dive.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            return {
                "status": "passed", "duration_minutes": 18.5,
                "video_file": "book_deep_dive_main.mp4",
                "subtitle_file": "book_deep_dive_subs.ass",
            }

        with patch(
            "scripts.book_deep_dive_duration.prepare_duration_script",
            return_value=(book_deep_dive.SCRIPT_PATH.read_text(encoding="utf-8"), {"status": "passed"}),
        ), patch(
            "scripts.book_deep_dive_assets.apply_manual_image_assets",
            return_value={"status": "not_configured"},
        ), patch.object(book_deep_dive, "_render_single_part", side_effect=fake_render_single):
            result = book_deep_dive.render()
        self.assertFalse(result["split_required"])
        self.assertEqual(len(result["parts"]), 1)
        self.assertEqual(result["parts"][0]["output_dir"], "book_deep_dive_output/crypto_king")
        import shutil
        shutil.rmtree(base_output, ignore_errors=True)
        for path in created:
            path.unlink(missing_ok=True)


class SplitPublishTests(unittest.TestCase):
    def test_over_limit_part_is_preview_only_not_uploaded(self):
        with tempfile.TemporaryDirectory() as directory:
            part_dir = Path(directory) / "part-2"
            part_dir.mkdir()
            part = {
                "part_number": 2, "total_parts": 2, "title_suffix": "下",
                "part_title": "測試集（下）", "estimated_minutes": 21.41,
                "needs_manual_review": True,
                "trim_reason": "對話層級裁切不足，保留原長度，請人工確認。",
            }
            result = book_deep_dive._publish_one_part(
                part, part_dir, youtube=None, research={"book": {}}, episode_number=3
            )
            self.assertEqual(result["status"], "preview_only_manual_review")
            marker = json.loads((part_dir / "BOOK_DEEP_DIVE_PREVIEW_ONLY.json").read_text(encoding="utf-8"))
            self.assertEqual(marker["part_title"], "測試集（下）")
            self.assertIn("人工確認", marker["reason"])
            self.assertFalse((part_dir / "BOOK_DEEP_DIVE_UPLOAD_RESULT.json").exists())

    def test_publish_records_part_number_in_log(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "log.json"
            entry = book_deep_dive.record_publish(
                "crypto_politics", {"video_id": "vid2"},
                log_path=log_path, part_number=2, part_title="測試集（下）",
            )
            self.assertEqual(entry["part_number"], 2)
            self.assertEqual(entry["part_title"], "測試集（下）")
            log = json.loads(log_path.read_text(encoding="utf-8"))
            self.assertEqual(log["publishes"][0]["part_number"], 2)


class SplitWorkflowTests(unittest.TestCase):
    def test_book_deep_dive_workflow_validates_each_part(self):
        workflow = (ROOT / ".github" / "workflows" / "book_deep_dive.yml").read_text(encoding="utf-8")
        self.assertIn("part-*/", workflow)
        self.assertIn("part_dirs", workflow)
        self.assertIn("BOOK_DEEP_DIVE_PART_DIR", workflow)


if __name__ == "__main__":
    unittest.main()
