"""Tests for bounded, parseable Daily research-context handoff."""
import json
import unittest

from scripts.research_context import build_research_context


class ResearchContextTests(unittest.TestCase):
    def test_small_packet_is_preserved_as_valid_json(self):
        report = {
            "research_provider": "notebooklm_py",
            "status": "success",
            "research_quality": {"status": "pass", "score": 92},
            "notebooklm_citations": [{"source": "來源 A", "url": "https://example.com/a"}],
            "research": {
                "core_question": "穩定幣主要在哪些公鏈流通？",
                "evidence_facts": [{"claim": "Ethereum 供給最大", "value": "$127B"}],
            },
        }
        encoded = build_research_context(report)
        packet = json.loads(encoded)
        self.assertEqual(packet["research_provider"], "notebooklm_py")
        self.assertEqual(packet["research"]["core_question"], "穩定幣主要在哪些公鏈流通？")
        self.assertEqual(packet["research_quality"]["status"], "pass")

    def test_large_packet_is_compacted_by_whole_fields_not_raw_json_slice(self):
        report = {
            "research_provider": "notebooklm_py",
            "status": "success",
            "research_quality": {"status": "pass", "score": 91, "notes": "品質診斷" * 200},
            "notebooklm_citations": [
                {"source": "來源 {}".format(i), "url": "https://example.com/{}".format(i),
                 "quote": "引用內容" * 200}
                for i in range(20)
            ],
            "research": {
                "core_question": "核心問題" * 300,
                "source_inventory": [{"title": "來源盤點" * 200, "url": "https://example.com"} for _ in range(20)],
                "event_timeline": [{"event": "事件時間線" * 200} for _ in range(20)],
                "evidence_facts": [{"claim": "關鍵證據" * 200, "value": "42"} for _ in range(20)],
                "analysis": [{"detail": "深度分析" * 200} for _ in range(20)],
                "editorial_recommendations": [{"angle": "編輯建議" * 200} for _ in range(20)],
            },
        }
        encoded = build_research_context(report, max_chars=2200)
        packet = json.loads(encoded)
        self.assertLessEqual(len(encoded), 2200)
        self.assertTrue(packet["context_truncated"])
        self.assertEqual(packet["research_provider"], "notebooklm_py")
        self.assertIn("core_question", packet["research"])
        self.assertIn("evidence_facts", packet["research"])


if __name__ == "__main__":
    unittest.main()
