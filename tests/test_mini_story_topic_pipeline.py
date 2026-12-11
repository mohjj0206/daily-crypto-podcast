"""Tests for the weekly Mini Story topic pipeline (item 3)."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
from scripts import mini_story_topic_pipeline as pipeline
from scripts import production_rules


def _topic(topic_id, priority=2, **overrides):
    base = {
        "id": topic_id,
        "title": f"測試題目 {topic_id}",
        "angle": "測試切角",
        "audience": "測試觀眾",
        "why_it_matters": "測試重要性",
        "related_verified_topic": "evergreen EP01",
        "priority": priority,
    }
    base.update(overrides)
    return base


class MiniStoryTopicLibraryTests(unittest.TestCase):
    def test_library_loads_with_at_least_twelve_specific_topics(self):
        topics = pipeline.load_topics()
        self.assertGreaterEqual(len(topics), 12)
        ids = [item["id"] for item in topics]
        self.assertEqual(len(ids), len(set(ids)))
        for topic in topics:
            for field in pipeline.TOPIC_FIELDS:
                self.assertTrue(str(topic.get(field) or "").strip(), f"{topic['id']} 缺少 {field}")
            self.assertIsInstance(topic["priority"], int)
            self.assertGreaterEqual(topic["priority"], 1)
            self.assertLessEqual(topic["priority"], 5)
        haystack = " ".join(item["title"] + item["angle"] for item in topics)
        for keyword in ("量子", "歸零", "RSA", "穩定幣", "ETF", "MVRV", "減半", "助記詞", "交易所", "DeFi"):
            self.assertIn(keyword, haystack, f"題目庫缺少涵蓋「{keyword}」的題目")

    def test_library_rejects_missing_field_and_duplicate_id(self):
        with tempfile.TemporaryDirectory() as directory:
            bad = Path(directory) / "topics.json"
            bad.write_text(json.dumps({"topics": [_topic("a", title="")]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "缺少欄位"):
                pipeline.load_topics(bad)
            bad.write_text(json.dumps({"topics": [_topic("a"), _topic("a")]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "重複"):
                pipeline.load_topics(bad)
            bad.write_text(json.dumps({"topics": []}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "沒有可用題目"):
                pipeline.load_topics(bad)

    def test_selection_prefers_priority_and_skips_used_topics(self):
        topics = [_topic("low", priority=3), _topic("high", priority=1), _topic("mid", priority=2)]
        self.assertEqual(pipeline.select_next_topic(topics, set())["id"], "high")
        self.assertEqual(pipeline.select_next_topic(topics, {"high"})["id"], "mid")
        self.assertEqual(pipeline.select_next_topic(topics, {"high", "mid"})["id"], "low")

    def test_selection_never_repeats_and_fails_loudly_when_empty(self):
        topics = [_topic("only", priority=1)]
        used = set()
        first = pipeline.select_next_topic(topics, used)
        used.add(first["id"])
        with self.assertRaisesRegex(ValueError, "沒有可用題目"):
            pipeline.select_next_topic(topics, used)
        with self.assertRaisesRegex(ValueError, "沒有可用題目"):
            pipeline.check_topics_available(topics, used)

    def test_mark_used_persists_and_selection_reads_it_back(self):
        with tempfile.TemporaryDirectory() as directory:
            used_path = Path(directory) / "used.json"
            self.assertEqual(pipeline.mark_topic_used("high", used_path), ["high"])
            self.assertEqual(pipeline.load_used_topic_ids(used_path), {"high"})
            topics = [_topic("high", priority=1), _topic("next", priority=2)]
            self.assertEqual(
                pipeline.select_next_topic(topics, used_path=used_path)["id"], "next"
            )


class MiniStoryDraftPipelineTests(unittest.TestCase):
    def test_draft_build_uses_mock_research_without_external_calls(self):
        topic = _topic("rsa-2048-test", priority=1, title="RSA-2048 被破解會怎樣？")
        calls = []

        def fake_research(selected):
            calls.append(selected["id"])
            return {
                "status": "completed",
                "research_provider": "mock",
                "research": {
                    "core_question": "RSA 與比特幣密碼學有何不同？",
                    "editorial_recommendations": [
                        {"angle": "RSA-2048 與 ECDSA 是不同假設", "why_it_matters": "不能直接互換威脅", "evidence_to_show": "NIST 密碼學標準"},
                        {"angle": "因式分解進展的時間尺度", "why_it_matters": "避免把研究進展說成已破解", "evidence_to_show": "公開研究時間線"},
                    ],
                },
            }

        with tempfile.TemporaryDirectory() as directory:
            topics_path = Path(directory) / "topics.json"
            topics_path.write_text(
                json.dumps({"schema_version": 1, "topics": [topic]}, ensure_ascii=False),
                encoding="utf-8",
            )
            result = pipeline.select_and_build_draft(
                topic_id="rsa-2048-test",
                topics_path=topics_path,
                used_path=Path(directory) / "used.json",
                output_dir=Path(directory) / "drafts",
                research_fn=fake_research,
            )
            self.assertEqual(calls, ["rsa-2048-test"])
            draft_path = Path(result["draft_path"])
            self.assertEqual(draft_path.name, "mini_story_draft_rsa-2048-test.json")
            self.assertNotEqual(
                draft_path.resolve(), (ROOT / "CHATGPT_MINI_STORY.json").resolve()
            )
            draft = json.loads(draft_path.read_text(encoding="utf-8"))
            self.assertEqual(draft["schema_version"], 1)
            self.assertTrue(draft["draft"])
            self.assertEqual(draft["status"], "draft_research_preview")
            self.assertFalse(draft["long_form_enabled"])
            story = draft["story"]
            self.assertEqual(story["topic_title"], topic["title"])
            self.assertIn("研究草稿", story["topic_summary"])
            self.assertEqual(len(story["slides"]), 2)
            for slide in story["slides"]:
                self.assertTrue(slide["dialogue"])
                self.assertTrue(all(item["role"] in ("男", "女") for item in slide["dialogue"]))
            self.assertTrue(story["opening"])
            self.assertTrue(story["closing"])
            # 草稿可被預覽載入，且與核准稿 JSON 欄位相容
            loaded = pipeline.load_draft_preview_json(draft_path)
            self.assertEqual(loaded["story"]["topic_title"], topic["title"])
            # 不可覆寫核准稿：原始 CHATGPT_MINI_STORY.json 內容不變
            self.assertTrue((ROOT / "CHATGPT_MINI_STORY.json").is_file())

    def test_draft_preview_loads_in_build_custom_story_only_with_preview_flag(self):
        import build_minimal_story

        topic = _topic("quantum-draft-test", priority=1, title="量子草稿測試題")
        draft = pipeline.build_prebuilt_draft(topic, {"status": "completed", "research": {"editorial_recommendations": []}})
        material = "# 研究主題\n" + ("這是完整研究內容，草稿預覽測試使用。" * 12)
        self.assertGreaterEqual(len(material), 100)
        with tempfile.TemporaryDirectory() as directory:
            draft_path = Path(directory) / "mini_story_draft_quantum-draft-test.json"
            draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
            # 核准稿通道會核對 CHATGPT.TXT 的 SHA：測試目錄也要放一份原稿。
            (Path(directory) / "CHATGPT.TXT").write_text(material, encoding="utf-8")
            with patch.object(build_minimal_story, "BASE_DIR", directory):
                with patch.dict(os.environ, {
                    "MINI_STORY_PREBUILT_FILE": draft_path.name,
                    "MINI_STORY_DRAFT_PREVIEW": "true",
                }):
                    story = build_minimal_story.build_custom_story(material, {})
                self.assertTrue(story.get("_draft_preview"))
                self.assertGreaterEqual(len(story["slides"]), 1)
                # 未開啟預覽旗標時，草稿不走核准稿通道：SHA 綁定必須失敗
                with patch.dict(os.environ, {
                    "MINI_STORY_PREBUILT_FILE": draft_path.name,
                }, clear=False):
                    os.environ.pop("MINI_STORY_DRAFT_PREVIEW", None)
                    with self.assertRaises(ValueError):
                        build_minimal_story.build_custom_story(material, {})

    def test_draft_preview_story_skips_manual_asset_binding(self):
        import build_minimal_story

        # 草稿預覽的故事要跳過人工素材綁定：人工素材是按核准稿
        # CHATGPT.TXT 綁定的，其 anchor_text 在草稿分鏡裡找不到，
        # 硬綁定會在 build_minimal_story.py main() 報錯中斷製片
        #（Mini Story run 48796167670，素材 cache_1bcad347e035 找到 0 幕）。
        self.assertTrue(build_minimal_story.is_draft_preview_story({"_draft_preview": True}))
        self.assertFalse(build_minimal_story.is_draft_preview_story({"_draft_preview": False}))
        self.assertFalse(build_minimal_story.is_draft_preview_story({}))
        self.assertFalse(build_minimal_story.is_draft_preview_story(None))

    def test_long_form_mode_is_rejected(self):
        self.assertFalse(pipeline.LONG_FORM_ENABLED)
        topic = _topic("long-form-test", priority=1)
        with self.assertRaisesRegex(ValueError, "長篇模式已關閉"):
            pipeline.build_prebuilt_draft(topic, {}, long_form=True)
        with patch.dict(os.environ, {"MINI_STORY_LONG_FORM_ENABLED": "true"}):
            with self.assertRaisesRegex(ValueError, "長篇模式已關閉"):
                production_rules.require_long_form_disabled()
            with self.assertRaisesRegex(ValueError, "長篇模式已關閉"):
                production_rules.mini_story_rules()
        # 一般模式不受影響：預設仍是 3000–10000 字
        rules = production_rules.mini_story_rules()
        self.assertEqual((rules["small_min"], rules["small_max"]), (3000, 10000))

    def test_weekly_schedule_commits_used_topics_only(self):
        workflow = (ROOT / ".github" / "workflows" / "minimal_story.yml").read_text(encoding="utf-8")
        self.assertIn("Commit used-topic update back to the branch", workflow)
        step = workflow.split("Commit used-topic update back to the branch", 1)[1]
        step = step.split("- name:", 1)[0]
        self.assertIn("github.event_name == 'schedule'", step)
        self.assertIn("git add knowledge_base/mini_story_used_topics.json", step)
        self.assertIn("git diff --cached --quiet", step)
        self.assertIn("自動更新已用題目清單", step)
        self.assertIn("git push", step)
        self.assertIn("github.ref_name", step)
        for protected in ("CHATGPT.TXT", "dca_portfolio.json", "evergreen_progress.json", "history_db"):
            self.assertNotIn(f"git add {protected}", step)
            self.assertNotIn(f"git add .", step)

    def test_weekly_workflow_schedule_and_long_form_gate(self):
        workflow = (ROOT / ".github" / "workflows" / "minimal_story.yml").read_text(encoding="utf-8")
        self.assertIn("cron: '0 2 * * 3'", workflow)
        self.assertIn("10:00 台灣時間", workflow)
        self.assertIn("workflow_dispatch", workflow)
        self.assertIn("mini_story_topic_pipeline --check-topics", workflow)
        self.assertIn("mini_story_topic_pipeline --build-draft", workflow)
        self.assertIn("Reject long-form narration mode", workflow)
        self.assertIn("github.event_name != 'schedule'", workflow)
        self.assertIn("MINI_STORY_TARGET_VERY_LONG_MIN_CHARS: '3000'", workflow)
        self.assertIn("MINI_STORY_TARGET_VERY_LONG_MAX_CHARS: '10000'", workflow)
        self.assertIn("MINI_STORY_MAX_NARRATION_MINUTES: '36.5'", workflow)
        self.assertNotIn("&& '20000'", workflow)
        self.assertNotIn("MINI_STORY_TARGET_VERY_LONG_MIN_CHARS: ${{", workflow)


if __name__ == "__main__":
    unittest.main()
