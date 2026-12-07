"""Offline tests for NotebookLM research-source synchronization."""

import unittest

from scripts.notebooklm_sync import (
    build_research_packet,
    build_notebooklm_research_prompt,
    extract_urls,
)


class NotebookLmSyncTests(unittest.TestCase):
    def test_extracts_unique_urls_and_trims_chinese_punctuation(self):
        text = (
            "來源：https://example.com/a；"
            "再次提及 https://example.com/a。"
            "另一個 https://example.org/b)."
        )
        self.assertEqual(
            extract_urls(text),
            ["https://example.com/a", "https://example.org/b"],
        )

    def test_includes_additional_workflow_urls(self):
        self.assertEqual(
            extract_urls("稿件沒有網址", "https://example.com/research"),
            ["https://example.com/research"],
        )

    def test_limits_url_count(self):
        text = "\n".join(
            f"https://example.com/{index}" for index in range(40)
        )
        self.assertEqual(len(extract_urls(text)), 25)

    def test_builds_traceable_packet_and_digest(self):
        packet, digest = build_research_packet(
            "mini_story",
            "比特幣研究",
            "本集研究內容",
            ["https://example.com/source"],
        )
        self.assertEqual(len(digest), 64)
        self.assertIn("可驗證事實", packet)
        self.assertIn("https://example.com/source", packet)
        self.assertIn("本集研究內容", packet)

    def test_research_prompt_requires_source_citations_and_separates_fact_from_analysis(self):
        prompt = build_notebooklm_research_prompt(
            "mini_story", "量子威脅", ["https://example.com/report"]
        )
        self.assertIn("來源未能證實", prompt)
        self.assertIn("【事實】", prompt)
        self.assertIn("【分析】", prompt)
        self.assertIn("https://example.com/report", prompt)
        self.assertIn("Mini Story", prompt)

    def test_packet_truncation_stays_under_api_byte_limit(self):
        packet, _ = build_research_packet(
            "daily", "測試", "資料" * 600000, []
        )
        self.assertLessEqual(len(packet.encode("utf-8")), 900000 + 200)


if __name__ == "__main__":
    unittest.main()
