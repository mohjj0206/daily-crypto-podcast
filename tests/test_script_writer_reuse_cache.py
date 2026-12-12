"""Regression tests for the daily script reuse cache freshness guard.

The REUSE_SCRIPT path lets a Muse-written cache_last_script.json skip
Gemini entirely. A stale cache must never be reused: only a cache stamped
with today's Asia/Taipei date may be loaded. Anything else (yesterday,
missing, malformed) falls back to normal generation.
"""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import script_writer

TAIPEI = timezone(timedelta(hours=8))


def _today_taipei():
    return datetime.now(TAIPEI).date().isoformat()


def _yesterday_taipei():
    return (datetime.now(TAIPEI).date() - timedelta(days=1)).isoformat()


def _valid_cache(cache_date):
    return {
        "script_structure_version": 5,
        "part1_raw": "第一部分",
        "part2_raw": "第二部分",
        "full_script": "[SLIDE_1] 比特汪：今天比特幣漲了三千美元。\n[SLIDE_2] 以太喵：以太也跟上，市場很熱鬧。",
        "ai_title": "測試標題",
        "video_title": "測試影片標題",
        "slide_news_details": [],
        "slide_news": [],
        "slide_24h_conditions": [],
        "dca_slide_caption": "",
        "dca_slide_body": "",
        "visual_slides": [
            {"title": "第一張", "body": "內容一"},
            {"title": "第二張", "body": "內容二"},
        ],
        "slide_count": 2,
        "cache_date": cache_date,
    }


class ReuseCacheFreshnessTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_cwd = os.getcwd()
        os.chdir(self._tmp.name)
        self._env = mock.patch.dict(os.environ, {"REUSE_SCRIPT": "true"})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        os.chdir(self._old_cwd)
        self._tmp.cleanup()

    def _write_cache(self, cache):
        Path(script_writer.SCRIPT_CACHE_PATH).write_text(
            json.dumps(cache, ensure_ascii=False), encoding="utf-8"
        )

    def test_fresh_cache_is_loaded(self):
        self._write_cache(_valid_cache(_today_taipei()))
        cached = script_writer.load_cached_script()
        self.assertIsNotNone(cached)
        self.assertEqual(cached["slide_count"], 2)

    def test_yesterday_cache_is_rejected(self):
        self._write_cache(_valid_cache(_yesterday_taipei()))
        self.assertIsNone(script_writer.load_cached_script())

    def test_missing_cache_date_is_rejected(self):
        cache = _valid_cache(_today_taipei())
        del cache["cache_date"]
        self._write_cache(cache)
        self.assertIsNone(script_writer.load_cached_script())

    def test_malformed_cache_date_is_rejected(self):
        self._write_cache(_valid_cache("2026/12/14"))
        self.assertIsNone(script_writer.load_cached_script())

    def test_save_cached_script_stamps_today(self):
        cache = _valid_cache("2000-01-01")
        script_writer.save_cached_script(cache)
        written = json.loads(
            Path(script_writer.SCRIPT_CACHE_PATH).read_text(encoding="utf-8")
        )
        self.assertEqual(written["cache_date"], _today_taipei())
        # A freshly saved cache must pass the guard.
        self.assertIsNotNone(script_writer.load_cached_script())

    def test_reuse_disabled_ignores_fresh_cache(self):
        self._write_cache(_valid_cache(_today_taipei()))
        with mock.patch.dict(os.environ, {"REUSE_SCRIPT": "false"}):
            self.assertIsNone(script_writer.load_cached_script())


if __name__ == "__main__":
    unittest.main()
