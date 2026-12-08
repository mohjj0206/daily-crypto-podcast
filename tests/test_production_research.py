"""Offline tests for production research assistance."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.production_research import (
    _daily_payload,
    _notebooklm_sync_status,
    _research_prompt,
    run_research_assist,
    run_mini_story_research_assist,
)


class ProductionResearchTests(unittest.TestCase):
    def test_empty_notebooklm_sync_is_not_reported_as_success(self):
        self.assertEqual(_notebooklm_sync_status([], [], False), "skipped")
        self.assertEqual(_notebooklm_sync_status([], [{"url": "x"}], False), "unavailable")
        self.assertEqual(_notebooklm_sync_status(["source-1"], [], False), "pending")
        self.assertEqual(_notebooklm_sync_status(["source-1"], [], True), "success")
        self.assertEqual(_notebooklm_sync_status(["source-1"], [{"url": "x"}], True), "partial")

    def test_daily_payload_keeps_market_facts_and_bounded_news(self):
        payload = _daily_payload({
            "cur_p": 91000,
            "btc_pct": -2.5,
            "entries": [{
                "title": "BTC report",
                "source_name": "Example",
                "url": "https://example.com/report",
                "full_text": "A" * 5000,
            }],
        })
        self.assertEqual(payload["cur_p"], 91000)
        self.assertEqual(payload["news"][0]["title"], "BTC report")
        self.assertLessEqual(len(payload["news"][0]["full_text"]), 2500)

    def test_prompt_demands_source_bound_claims_and_preserves_story_narration(self):
        prompt = _research_prompt(
            "mini_story",
            "量子威脅",
            "來源：https://example.com/quantum",
            ["https://example.com/quantum"],
            story={"opening": [{"role": "男", "text": "這是原始口播"}]},
        )
        self.assertIn("只依據本次輸入，不可用外部記憶補造事實", prompt)
        self.assertIn("https://example.com/quantum", prompt)
        self.assertIn("這是原始口播", prompt)
        self.assertIn("不得改寫、縮短、重排或覆蓋核准口播", prompt)
        self.assertIn("source_inventory", prompt)
        self.assertIn("event_timeline", prompt)
        self.assertIn("alternative_scenarios", prompt)
        self.assertIn("editorial_recommendations", prompt)

    def test_research_failure_is_reported_without_raising(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {}, clear=True), patch(
                "scripts.production_research._sync_notebook",
                return_value={"status": "skipped"},
            ), patch(
                "scripts.production_research.call_gemini",
                side_effect=RuntimeError("provider unavailable"),
            ):
                old = os.getcwd()
                try:
                    os.chdir(directory)
                    report = run_research_assist(
                        "daily", "Daily 測試", "本集資料 https://example.com/source"
                    )
                finally:
                    os.chdir(old)
            self.assertEqual(report["status"], "degraded")
            self.assertEqual(report["notebooklm_sync"]["status"], "skipped")
            self.assertTrue(Path(directory, "daily_research_assist.json").is_file())
            saved = json.loads(Path(directory, "daily_research_assist.json").read_text(encoding="utf-8"))
            self.assertIn("research_error", saved)

    def test_success_writes_structured_report(self):
        result = {
            "core_question": "市場是否出現需求轉弱？",
            "evidence_facts": [],
            "analysis": [],
            "claims_to_verify": [],
            "source_conflicts": [],
            "editorial_recommendations": ["核對 ETF 資金流日期"],
            "do_not_state_as_fact": ["不要將交易所流出直接稱為買進"],
            "overall_confidence": "medium",
            "coverage_note": "來源有限",
        }
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {}, clear=True), patch(
                "scripts.production_research._sync_notebook",
                return_value={"status": "success"},
            ), patch(
                "scripts.production_research.call_gemini",
                return_value=json.dumps(result, ensure_ascii=False),
            ):
                old = os.getcwd()
                try:
                    os.chdir(directory)
                    report = run_research_assist("mini_story", "測試故事", "研究來源")
                finally:
                    os.chdir(old)
            self.assertEqual(report["status"], "success")
            self.assertTrue(Path(directory, "mini_story_research_assist.md").is_file())


    def test_daily_prefers_notebooklm_cited_answer_before_gemini(self):
        answer = {
            "core_question": "本集核心問題",
            "source_inventory": [],
            "event_timeline": [],
            "alternative_scenarios": [],
            "watchlist": [],
            "evidence_facts": [{"claim": "來源事實", "value": "42", "source": "來源 1"}],
            "analysis": [],
            "claims_to_verify": [],
            "source_conflicts": [],
            "editorial_recommendations": [],
            "do_not_state_as_fact": [],
        }
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {
                "NOTEBOOKLM_AUTH_JSON": '{"cookies":[]}',
                "NOTEBOOKLM_NOTEBOOK_ID": "notebooks/test-notebook",
            }), patch(
                "scripts.production_research._sync_notebook",
                return_value={"status": "success", "sources_ready": True, "source_ids": ["source-1"]},
            ), patch(
                "scripts.production_research.ask_notebooklm_research",
                return_value={"status": "success", "research": answer,
                              "answer": '{"core_question":"本集核心問題"}',
                              "references": [{"citation_number": 1, "source_id": "source-1"}]},
            ) as notebook_query, patch(
                "scripts.production_research.call_gemini",
                side_effect=AssertionError("Gemini must not override a successful NotebookLM answer"),
            ):
                old = os.getcwd()
                try:
                    os.chdir(directory)
                    report = run_research_assist("daily", "Daily 測試", "本集研究來源")
                finally:
                    os.chdir(old)
        self.assertEqual(report["research_provider"], "notebooklm_py")
        self.assertEqual(report["status"], "success")
        self.assertIn("research_quality", report)
        self.assertEqual(report["research_quality"]["status"], "pass")
        self.assertEqual(report["notebooklm_citations"][0]["source_id"], "source-1")
        notebook_query.assert_called_once()

    def test_mini_story_adds_notebooklm_research_without_changing_approved_script(self):
        story = {
            "topic_title": "核准故事",
            "opening": [{"role": "男", "text": "原始旁白不可變更"}],
            "slides": [],
            "closing": [],
        }
        original = json.dumps(story, ensure_ascii=False, sort_keys=True)
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {
                "NOTEBOOKLM_AUTH_JSON": '{"cookies":[]}',
                "NOTEBOOKLM_NOTEBOOK_ID": "test-notebook",
            }), patch(
                "scripts.production_research._sync_notebook",
                return_value={"status": "success", "sources_ready": True, "source_ids": ["story-source"]},
            ), patch(
                "scripts.production_research.ask_notebooklm_research",
                return_value={"status": "success", "research": {"core_question": "核對"},
                              "answer": "NotebookLM 旁證", "references": [{"source_id": "story-source"}]},
            ):
                old = os.getcwd()
                try:
                    os.chdir(directory)
                    report = run_mini_story_research_assist("原稿來源", story)
                finally:
                    os.chdir(old)
        self.assertEqual(json.dumps(story, ensure_ascii=False, sort_keys=True), original)
        self.assertEqual(report["notebooklm_query_status"], "success")
        self.assertIn("research_quality", report["research"])
        self.assertEqual(
            report["research"]["notebooklm_research"]["citations"][0]["source_id"],
            "story-source",
        )

    def test_query_preflight_distinguishes_missing_auth_from_unready_sources(self):
        from scripts.production_research import _notebooklm_query_preflight

        self.assertEqual(
            _notebooklm_query_preflight({"sources_ready": False})["status"],
            "skipped",
        )
        with patch.dict(os.environ, {}, clear=True):
            result = _notebooklm_query_preflight({
                "sources_ready": True,
                "source_ids": ["source-1"],
            })
        self.assertEqual(result["status"], "not_configured")
        self.assertIn("NOTEBOOKLM_AUTH_JSON", result["reason"])

    def test_mini_story_source_sync_is_not_mislabeled_as_notebooklm_research(self):
        story = {
            "topic_title": "來源同步測試",
            "opening": [{"role": "男", "text": "核准口播不變。"}],
            "slides": [],
            "closing": [],
        }
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {}, clear=True
        ), patch(
            "scripts.production_research._sync_notebook",
            return_value={
                "status": "success",
                "sources_ready": True,
                "source_ids": ["source-1"],
                "source_count": 1,
            },
        ), patch(
            "scripts.production_research.ask_notebooklm_research",
            side_effect=AssertionError("Q&A must not run without browser auth"),
        ):
            old = os.getcwd()
            try:
                os.chdir(directory)
                report = run_mini_story_research_assist("原稿", story)
                saved = json.loads(
                    Path(directory, "mini_story_research_assist.json").read_text(encoding="utf-8")
                )
            finally:
                os.chdir(old)

        self.assertEqual(report["notebooklm_sync"]["status"], "success")
        self.assertEqual(report["notebooklm_query_status"], "not_configured")
        self.assertEqual(report["notebooklm_execution_mode"], "source_sync_only")
        self.assertEqual(report["research_provider"], "deterministic_source_audit")
        self.assertIn(
            "NOTEBOOKLM_AUTH_JSON",
            report["research"]["notebooklm_research"]["reason"],
        )
        self.assertEqual(saved["notebooklm_execution_mode"], "source_sync_only")

    def test_mini_story_audit_is_deterministic_and_does_not_call_ai(self):
        with tempfile.TemporaryDirectory() as directory:
            story = {
                "topic_title": "測試故事",
                "opening": [{"role": "男", "text": "2026年12月07日，比特幣價格是 123,456 美元。"}],
                "slides": [],
                "closing": [],
            }
            with patch(
                "scripts.production_research._sync_notebook",
                return_value={"status": "success"},
            ), patch(
                "scripts.production_research.call_gemini",
                side_effect=AssertionError("Mini Story must not call a generative provider"),
            ):
                old = os.getcwd()
                try:
                    os.chdir(directory)
                    report = run_mini_story_research_assist("研究原稿沒有這組數字", story)
                finally:
                    os.chdir(old)
            self.assertEqual(report["research_provider"], "deterministic_source_audit")
            self.assertEqual(report["status"], "completed")
            self.assertGreater(report["research"]["source_consistency"]["tokens_not_found_in_source"], 0)
            self.assertTrue(Path(directory, "mini_story_research_assist.json").is_file())


if __name__ == "__main__":
    unittest.main()
