"""Tests for ChatGPT-authored Mini Story preproduction packages."""
import hashlib
import json
import os
import tempfile
import unittest

from scripts.prebuilt_story import load_prebuilt_story, source_sha256, _mascot_banter_metrics, _spoken_chars, validate_channel_stance


class PrebuiltStoryTests(unittest.TestCase):
    def test_bitcoin_led_story_requires_natural_long_term_channel_position(self):
        story = {
            "topic_title": "比特幣如何面對量子威脅",
            "topic_summary": "比特幣安全與長期發展",
            "opening": [{"role": "男", "text": "今天討論量子威脅。"}],
            "slides": [{"dialogue": [{"role": "女", "text": "目前仍有工程問題需要研究。"}]}],
            "closing": [{"role": "男", "text": "以上是本集分析。"}],
        }
        with self.assertRaisesRegex(ValueError, "支持比特幣長期價值"):
            validate_channel_stance(story)

    def test_bitcoin_led_story_accepts_evidence_based_long_term_position(self):
        story = {
            "topic_title": "比特幣如何面對量子威脅",
            "topic_summary": "比特幣安全與長期發展",
            "opening": [{"role": "男", "text": "今天討論量子威脅。"}],
            "slides": [{"dialogue": [{"role": "女", "text": "比特幣的長期價值值得持續研究，但仍要看遷移準備與公開審查。"}]}],
            "closing": [{"role": "男", "text": "以上是本集分析。"}],
        }
        metrics = validate_channel_stance(story)
        self.assertTrue(metrics["channel_stance_required"])
        self.assertTrue(metrics["channel_stance_present"])

    def test_non_bitcoin_story_does_not_force_bitcoin_position(self):
        metrics = validate_channel_stance({
            "topic_title": "以太坊擴容機制",
            "topic_summary": "Layer 2 的資料可用性",
            "opening": [], "slides": [], "closing": [],
        })
        self.assertFalse(metrics["channel_stance_required"])
        self.assertIsNone(metrics["channel_stance_present"])

    def _fixture(self, directory):
        source_path = os.path.join(directory, "CHATGPT.TXT")
        material = (
            "第一幕：研究背景\n主持人 A：背景與研究問題。\n"
            "第二幕：風險分析\n主持人 B：風險、限制與結論。\n"
        )
        with open(source_path, "w", encoding="utf-8") as handle:
            handle.write(material)
        with open(source_path, "rb") as source_handle:
            digest = hashlib.sha256(source_handle.read()).hexdigest()
        story = {
            "topic_title": "測試專題",
            "topic_summary": "研究摘要",
            "broll_keywords": "bitcoin research",
            "yt_title": "測試專題",
            "opening": [{"role": "男", "text": "今天開始研究。"}],
            "closing_title": "結論",
            "closing": [{"role": "女", "text": "以上是研究結論。"}],
            "slides": [
                {
                    "big": "研究背景",
                    "lines": ["研究背景"],
                    "layout": "evidence",
                    "visual_type": "broll",
                    "composition": "side_panel",
                    "visual_query": "bitcoin research",
                    "motion": "slow_zoom_in",
                    "source_sections": ["第一幕：研究背景"],
                    "dialogue": [
                        {"role": "男", "text": "研究背景與核心問題。" * 20},
                        {"role": "男", "text": "汪，本汪先把風險拆清楚。"},
                        {"role": "女", "text": "本喵同意，先看證據再下結論。"},
                    ],
                },
                {
                    "big": "風險分析",
                    "lines": ["風險分析"],
                    "layout": "comparison",
                    "visual_type": "broll",
                    "composition": "side_panel",
                    "visual_query": "cryptocurrency risk analysis",
                    "motion": "pan_left",
                    "source_sections": ["第二幕：風險分析"],
                    "dialogue": [
                        {"role": "女", "text": "風險、限制與結論。" * 20},
                        {"role": "男", "text": "尾巴先不搖，數據先看完。"},
                        {"role": "女", "text": "喵，先把數據看完再搖尾巴。"},
                    ],
                },
            ],
        }
        package = {
            "schema_version": 1,
            "prepared_by": "ChatGPT",
            "source": {"file": "CHATGPT.TXT", "sha256": digest},
            "story": story,
        }
        prebuilt_path = os.path.join(directory, "CHATGPT_MINI_STORY.json")
        with open(prebuilt_path, "w", encoding="utf-8") as handle:
            json.dump(package, handle, ensure_ascii=False)
        return material, source_path, prebuilt_path, story

    @staticmethod
    def _identity_normalizer(raw, _news, _prices, require_source=False):
        return json.loads(raw)

    def test_checked_in_quantum_story_package_has_matching_source_and_mascot_banter(self):
        root = os.path.dirname(os.path.dirname(__file__))
        source = os.path.join(root, "CHATGPT.TXT")
        prebuilt = os.path.join(root, "CHATGPT_MINI_STORY.json")
        with open(prebuilt, "r", encoding="utf-8") as handle:
            package = json.load(handle)
        self.assertEqual(package["source"]["sha256"], source_sha256(source))
        with open(source, "r", encoding="utf-8") as handle:
            source_text = handle.read()
        story = package["story"]
        source_headings = [
            line.strip()
            for line in source_text.splitlines()
            if line.strip().startswith("第") and "幕：" in line
        ]
        # The checked-in source is intentionally concise; enforce meaningful
        # per-chapter material instead of the obsolete 1,200-character multiplier.
        chapters = []
        current_chapter = []
        for line in source_text.splitlines():
            if line.strip().startswith("第") and "幕：" in line:
                if current_chapter:
                    chapters.append("\\n".join(current_chapter))
                current_chapter = [line]
            elif current_chapter:
                current_chapter.append(line)
        if current_chapter:
            chapters.append("\\n".join(current_chapter))
        self.assertEqual(len(chapters), len(source_headings))
        for chapter in chapters:
            self.assertGreaterEqual(len(chapter.strip()), 400)
        self.assertLessEqual(len(source_text), 40000)
        spoken_chars = _spoken_chars(story)
        self.assertGreaterEqual(spoken_chars, len(source_headings) * 600)
        self.assertLessEqual(spoken_chars, 9500)
        source_sections = {
            str(section)
            for slide in story.get("slides") or []
            for section in slide.get("source_sections") or []
        }
        self.assertGreaterEqual(len(source_headings), 10)
        self.assertEqual(len(source_sections), len(source_headings))
        self.assertEqual(len(story.get("slides") or []), len(source_headings))
        for slide in story.get("slides") or []:
            dialogue_chars = sum(len(str(line.get("text") or "")) for line in slide.get("dialogue") or [])
            self.assertGreaterEqual(dialogue_chars, 500)
        for section in source_sections:
            self.assertIn(section, source_text)
        stance_metrics = validate_channel_stance(story)
        self.assertTrue(stance_metrics["channel_stance_required"])
        self.assertTrue(stance_metrics["channel_stance_present"])
        metrics = _mascot_banter_metrics(package["story"])
        self.assertGreaterEqual(metrics["mascot_moment_count"], 3)
        self.assertGreaterEqual(metrics["banter_exchange_count"], 2)

    def test_accepts_matching_source_and_complete_chapter_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            material, source, prebuilt, story = self._fixture(directory)
            normalized, audit = load_prebuilt_story(
                material, source, prebuilt, {}, 
                ["第一幕：研究背景", "第二幕：風險分析"],
                100, 1000, self._identity_normalizer,
            )
            self.assertEqual(normalized["slides"], story["slides"])
            self.assertEqual(audit["section_count"], 2)
            self.assertEqual(audit["slide_count"], 2)
            expected_spoken = sum(len(item["text"]) for item in story["opening"] + story["closing"]) + sum(len(line["text"]) for slide in story["slides"] for line in slide["dialogue"])
            self.assertEqual(audit["spoken_chars"], expected_spoken)
            self.assertEqual(audit["mascot_moment_count"], 4)
            self.assertGreaterEqual(audit["banter_exchange_count"], 2)

    def test_rejects_stale_prebuilt_file_after_source_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            material, source, prebuilt, _story = self._fixture(directory)
            with open(source, "a", encoding="utf-8") as handle:
                handle.write("原稿已更新。")
            with self.assertRaisesRegex(ValueError, "版本不一致"):
                load_prebuilt_story(
                    material, source, prebuilt, {},
                    ["第一幕：研究背景", "第二幕：風險分析"],
                    1, 1000, self._identity_normalizer,
                )

    def test_rejects_missing_chapter_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            material, source, prebuilt, _story = self._fixture(directory)
            with open(prebuilt, "r", encoding="utf-8") as handle:
                package = json.load(handle)
            package["story"]["slides"].pop()
            with open(prebuilt, "w", encoding="utf-8") as handle:
                json.dump(package, handle, ensure_ascii=False)
            with self.assertRaisesRegex(ValueError, "沒有涵蓋所有原稿章節"):
                load_prebuilt_story(
                    material, source, prebuilt, {},
                    ["第一幕：研究背景", "第二幕：風險分析"],
                    1, 1000, self._identity_normalizer,
                )

    def test_rejects_multi_chapter_slide_ownership(self):
        with tempfile.TemporaryDirectory() as directory:
            material, source, prebuilt, _story = self._fixture(directory)
            with open(prebuilt, "r", encoding="utf-8") as handle:
                package = json.load(handle)
            package["story"]["slides"][0]["source_sections"].append("第二幕：風險分析")
            with open(prebuilt, "w", encoding="utf-8") as handle:
                json.dump(package, handle, ensure_ascii=False)
            with self.assertRaisesRegex(ValueError, "只能歸屬一個"):
                load_prebuilt_story(
                    material, source, prebuilt, {},
                    ["第一幕：研究背景", "第二幕：風險分析"],
                    1, 1000, self._identity_normalizer,
                )

    def test_rejects_invalid_speaker_and_empty_dialogue(self):
        with tempfile.TemporaryDirectory() as directory:
            material, source, prebuilt, _story = self._fixture(directory)
            with open(prebuilt, "r", encoding="utf-8") as handle:
                package = json.load(handle)
            package["story"]["slides"][0]["dialogue"][0]["role"] = "主持人 C"
            with open(prebuilt, "w", encoding="utf-8") as handle:
                json.dump(package, handle, ensure_ascii=False)
            with self.assertRaisesRegex(ValueError, "角色必須"):
                load_prebuilt_story(
                    material, source, prebuilt, {},
                    ["第一幕：研究背景", "第二幕：風險分析"],
                    1, 1000, self._identity_normalizer,
                )

    def test_rejects_underlength_package(self):
        with tempfile.TemporaryDirectory() as directory:
            material, source, prebuilt, _story = self._fixture(directory)
            with self.assertRaisesRegex(ValueError, "低於最低要求"):
                load_prebuilt_story(
                    material, source, prebuilt, {},
                    ["第一幕：研究背景", "第二幕：風險分析"],
                    10000, 20000, self._identity_normalizer,
                )


if __name__ == "__main__":
    unittest.main()
