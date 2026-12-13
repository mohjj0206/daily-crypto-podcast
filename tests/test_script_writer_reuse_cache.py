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


# ── B-R1：重用路徑補 _body_timeline ──────────────────────────────────────
# 2026-12-13 日報基準 B 在渲染器第一張投影片就被拒絕：
#   RuntimeError: 第 1 張簡報的文字節點與口播時間軸不匹配：nodes=0, timestamps=0
# Muse 寫的快取只有 title/body，沒有 _body_timeline；Gemini 路徑產稿時會跑
# fill_slide_bodies_from_narration（:1223），重用分支卻直接 return cached。
# 以下測試用一份不帶 _body_timeline、對話格式與真實 Muse 劇本相同（男／女、
# 獨立 [SLIDE_n] 錨點行）的快取走 generate_script，確認回傳的投影片都帶著
# 渲染器要的 _body_timeline，且與揭示時間戳一一對應。

_FILLABLE_SCRIPT = (
    "[SLIDE_1]\n"
    "男：比特幣 ETF 終結六週流出，單週淨流入創下新高。\n"
    "女：沒錯，機構資金回流的速度比市場預期的還要快。\n"
    "男：價格站回四萬七千美元，短線氣氛明顯轉暖。\n"
    "女：不過別忘了，宏觀環境仍然充滿不確定性。\n"
    "[SLIDE_2]\n"
    "男：第二個重點是 Ledger 漏洞，官方已經緊急修補。\n"
    "女：使用硬體錢包的朋友，記得先更新韌體再操作。\n"
    "男：資產安全永遠是第一順位，不要心存僥倖。\n"
    "女：今天的晨報就到這裡，明天同一時間再見。\n"
)


def _fillable_cache():
    cache = _valid_cache(_today_taipei())
    cache["full_script"] = _FILLABLE_SCRIPT
    cache["visual_slides"] = [
        {"title": "第一張", "body": "內容一"},
        {"title": "第二張", "body": "內容二"},
    ]
    return cache


class ReuseCacheBodyTimelineTests(unittest.TestCase):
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

    def _generate(self, cache):
        self._write_cache(cache)
        return script_writer.generate_script(
            {"entries": []},
            {},
            {"is_test": True, "show_dca": False, "today_str": "2026-12-13"},
        )

    def test_reused_cache_gets_body_timeline(self):
        result = self._generate(_fillable_cache())
        slides = result["visual_slides"]
        self.assertEqual(len(slides), 2)
        for slide in slides:
            timeline = slide.get("_body_timeline") or []
            self.assertTrue(timeline, "重用快取的每張投影片都要有非空 _body_timeline")
            for item in timeline:
                self.assertIn("dialogue_index", item)
                self.assertIn("fragment_index", item)
                self.assertIn("fragment_count", item)
            self.assertTrue(slide.get("_narration_text"))
        # 標題不被 fill 改寫；body 會改寫為口播短句，正是渲染器要的格式。
        self.assertEqual([s["title"] for s in slides], ["第一張", "第二張"])

    def test_reused_cache_reveal_timestamps_match_body_timeline(self):
        # media/main_renderer.py 的硬性要求：每張投影片 _body_timeline 非空，
        # 且長度等於 compute_slide_reveal_timestamps 算出的揭示時間數，
        # 否則整支片拒絕輸出（基準 B 的 nodes=0 失敗就是這一關）。
        from media.timeline import (
            compute_slide_reveal_timestamps,
            extract_dialogues_and_slide_anchors,
        )

        result = self._generate(_fillable_cache())
        slides = result["visual_slides"]
        dialogues, anchors = extract_dialogues_and_slide_anchors(
            result["full_script"], len(slides)
        )
        results = [
            (idx, f"line{idx}.mp3", text, 3.0)
            for idx, (_role, text) in enumerate(dialogues)
        ]
        reveal_map = compute_slide_reveal_timestamps(
            results, anchors, len(slides), slides
        )
        for slide_number, slide in enumerate(slides, 1):
            timeline = slide.get("_body_timeline") or []
            reveal_times = reveal_map.get(slide_number) or []
            self.assertTrue(timeline, f"第 {slide_number} 張投影片 timeline 不可為空")
            self.assertEqual(
                len(timeline),
                len(reveal_times),
                f"第 {slide_number} 張投影片 nodes={len(timeline)} "
                f"timestamps={len(reveal_times)}，渲染器會拒絕輸出",
            )

    def test_unfillable_cache_falls_back_to_generation(self):
        # 補不上 _body_timeline 的快取（對話片段都太短、無可用內容）視為不可用，
        # 必須改走正常產稿，不能回傳缺 timeline 的快取，也不能讓整集死掉。
        cache = _fillable_cache()
        cache["full_script"] = (
            "[SLIDE_1]\n男：好。\n女：嗯。\n[SLIDE_2]\n男：啊。\n女：喔。\n"
        )
        self._write_cache(cache)
        mdata = {
            "entries": [
                {
                    "title": "測試新聞",
                    "summary": "測試摘要",
                    "full_text": "測試正文",
                    "source_name": "Test",
                    "event_sources": ["Test"],
                    "event_source_count": 1,
                    "event_cluster_size": 1,
                }
            ],
            "cur_p": 48000.0,
            "btc_pct": -2.0,
            "ma100d": 50000.0,
            "ma200d": 60000.0,
            "ma100w": 40000.0,
            "ma200w": 30000.0,
            "spot_prices": {},
            "cdata": {},
            "data_fetched_at": "2026-12-13 04:30",
            "coins_summary": "BTC 48000 美元，ETH 1700 美元。",
        }
        # Gemini 路徑在第一次 call_gemini 之前就會讀 knowledge_base 裡的資料檔；
        # 把 repo 的真實目錄複製進 temp cwd，讓測試走到 call_gemini 那一步。
        import shutil

        shutil.copytree(
            Path(self._old_cwd) / "knowledge_base",
            Path("knowledge_base"),
            dirs_exist_ok=True,
        )
        with mock.patch.object(
            script_writer, "call_gemini", side_effect=RuntimeError("gemini-stub")
        ):
            with self.assertRaisesRegex(RuntimeError, "gemini-stub"):
                script_writer.generate_script(
                    mdata,
                    {},
                    {"is_test": True, "show_dca": False, "today_str": "2026-12-13"},
                )


if __name__ == "__main__":
    unittest.main()
