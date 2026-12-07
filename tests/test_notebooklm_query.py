"""Offline tests for the optional NotebookLM Q&A adapter."""
import os
import unittest
from unittest.mock import patch

from scripts.notebooklm_query import (
    _normalise_notebook_id,
    ask_notebooklm_research,
    parse_research_answer,
)


class NotebookLmQueryTests(unittest.TestCase):
    def test_parses_plain_json(self):
        self.assertEqual(
            parse_research_answer('{"core_question":"BTC","evidence_facts":[]}'),
            {"core_question": "BTC", "evidence_facts": []},
        )

    def test_parses_fenced_json_with_surrounding_text(self):
        answer = '研究結果如下：\n```json\n{"claims_to_verify":[]}\n```'
        self.assertEqual(parse_research_answer(answer), {"claims_to_verify": []})

    def test_returns_none_for_non_json_answer(self):
        self.assertIsNone(parse_research_answer("目前來源不足，無法確認。"))

    def test_normalises_official_notebook_resource_name(self):
        self.assertEqual(_normalise_notebook_id("notebooks/abc123"), "abc123")
        self.assertEqual(_normalise_notebook_id("abc123"), "abc123")

    def test_missing_auth_is_a_nonfatal_skip(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                ask_notebooklm_research("abc", "test"),
                {
                    "status": "skipped",
                    "reason": "NOTEBOOKLM_AUTH_JSON secret is not configured",
                },
            )

    def test_bad_auth_is_redacted(self):
        with patch.dict(os.environ, {"NOTEBOOKLM_AUTH_JSON": "not-a-secret-json"}):
            result = ask_notebooklm_research("abc", "test")
        self.assertEqual(result["status"], "unavailable")
        self.assertNotIn("not-a-secret-json", str(result))


if __name__ == "__main__":
    unittest.main()
