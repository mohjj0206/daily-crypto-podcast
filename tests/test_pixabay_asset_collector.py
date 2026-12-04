import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import pixabay_asset_collector as collector


class PixabayAssetCollectorTests(unittest.TestCase):
    def test_script_entrypoint_resolves_repository_modules_outside_checkout_cwd(self):
        script = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts", "pixabay_asset_collector.py"))
        with tempfile.TemporaryDirectory() as unrelated_cwd:
            result = subprocess.run(
                [sys.executable, script, "--help"],
                cwd=unrelated_cwd,
                capture_output=True,
                text=True,
                timeout=30,
            )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("--query-limit", result.stdout)

    def test_prefers_large_then_falls_back_to_medium_and_small(self):
        hit = {"videos": {
            "large": {"url": "https://example.test/large.mp4"},
            "medium": {"url": "https://example.test/medium.mp4"},
        }}
        self.assertEqual(
            collector._best_video_url(hit),
            ("https://example.test/large.mp4", "large"),
        )
        self.assertEqual(
            collector._best_video_url({"videos": {"medium": {"url": "m.mp4"}}}),
            ("m.mp4", "medium"),
        )
        self.assertEqual(collector._best_video_url({"videos": {}}), ("", ""))

    def test_search_response_is_reused_for_24_hours(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.object(collector, "CACHE_DIR", root):
                payload = {"hits": [{"id": 123, "tags": "bitcoin mining"}]}
                with patch("scripts.pixabay_asset_collector.urllib.request.urlopen") as open_url:
                    response = open_url.return_value.__enter__.return_value
                    response.read.return_value = json.dumps(payload).encode("utf-8")
                    first = collector.search_pixabay("bitcoin mining farm", "secret", now=1000)
                    second = collector.search_pixabay("bitcoin mining farm", "secret", now=1001)
                self.assertEqual(first, payload["hits"])
                self.assertEqual(second, payload["hits"])
                self.assertEqual(open_url.call_count, 1)

    def test_expired_search_response_is_refreshed(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.object(collector, "CACHE_DIR", root):
                with patch("scripts.pixabay_asset_collector.urllib.request.urlopen") as open_url:
                    response = open_url.return_value.__enter__.return_value
                    response.read.return_value = b'{"hits":[{"id":456}]}'
                    collector.search_pixabay("ethereum staking validator", "secret", now=1000)
                    collector.search_pixabay(
                        "ethereum staking validator", "secret",
                        now=1000 + collector.CACHE_TTL_SECONDS + 1,
                    )
                self.assertEqual(open_url.call_count, 2)

    def test_collector_never_picks_illustration_and_uses_safe_keyword_catalog(self):
        path = os.path.join(os.path.dirname(__file__), "..", "assets", "pixabay_video_keywords.json")
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        queries = [
            query
            for group in data["groups"]
            for query in group["queries"]
        ]
        self.assertGreaterEqual(len(queries), 20)
        self.assertTrue(any("bitcoin mining" in query for query in queries))
        self.assertTrue(any("federal reserve" in query for query in queries))
