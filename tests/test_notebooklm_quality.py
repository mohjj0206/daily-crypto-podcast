"""Deterministic research report quality checks."""
import unittest

from scripts.notebooklm_quality import evaluate_research_quality


class NotebookLmQualityTests(unittest.TestCase):
    def test_complete_cited_report_passes(self):
        report = {
            "core_question": "ETF 資金流是否轉弱？",
            "source_inventory": [],
            "event_timeline": [],
            "evidence_facts": [{"claim": "資金流", "value": "42", "source": "來源 A"}],
            "analysis": [],
            "claims_to_verify": [],
            "source_conflicts": [],
            "editorial_recommendations": [],
            "do_not_state_as_fact": [],
            "alternative_scenarios": [],
            "watchlist": [],
        }
        result = evaluate_research_quality(report, [{"source_id": "source-1"}])
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["score"], 100)

    def test_missing_citations_is_review_not_success(self):
        report = {
            "core_question": "BTC 需求是否轉弱？",
            "evidence_facts": [{"claim": "交易量", "value": "42", "source": ""}],
            "analysis": [],
            "claims_to_verify": [],
            "source_conflicts": [],
            "editorial_recommendations": [],
            "do_not_state_as_fact": [],
        }
        result = evaluate_research_quality(report, [])
        self.assertEqual(result["status"], "review")
        self.assertTrue(any("引用" in issue for issue in result["issues"]))

    def test_malformed_schema_is_reported(self):
        result = evaluate_research_quality({"core_question": "問題"}, [])
        self.assertEqual(result["status"], "review")
        self.assertIn("evidence_facts", result["issues"][0])


if __name__ == "__main__":
    unittest.main()
