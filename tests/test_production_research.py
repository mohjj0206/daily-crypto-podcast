"""Offline tests for production research assistance."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.production_research import (
    _daily_payload,
    _research_prompt,
    run_research_assist,
    run_mini_story_research_assist,
)


class ProductionResearchTests(unittest.TestCase):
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
        self.assertIn("不可改寫或縮短原稿", prompt)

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
