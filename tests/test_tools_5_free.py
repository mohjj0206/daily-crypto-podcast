"""Small tests for the 5 free tools (tools-5-free round).

Fixtures are generated at runtime (no binary files are committed -- the
GitHub connector push is text-only). Real-engine tests are skipped when the
optional library is not installed; the fail-safe path is always tested.
Run alone, never in parallel with other tests:
    /home/hatch/.venvs/dcp/bin/python -m unittest tests.test_tools_5_free -v
"""
import importlib.util
import json
import math
import os
import struct
import sys
import tempfile
import unittest
import wave
from unittest.mock import patch

from PIL import Image, ImageDraw

from media import background_removal, openverse_client, upscale
from scripts.verify_subtitles_whisper import compare_timeline, main as whisper_main

HAS_REMBG = importlib.util.find_spec("rembg") is not None
HAS_WHISPER = (
    importlib.util.find_spec("whisper") is not None
    or importlib.util.find_spec("faster_whisper") is not None
)
HAS_REALESRGAN = importlib.util.find_spec("realesrgan") is not None

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _make_test_image(path, size=(320, 240)):
    """Solid white background with a red disc in the middle."""
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    draw.ellipse(
        (size[0] // 4, size[1] // 4, 3 * size[0] // 4, 3 * size[1] // 4),
        fill="red",
    )
    image.save(path)
    return path


def _make_tone_wav(path, seconds=3.0, freq=440.0, rate=16000):
    """A plain sine tone (no speech) -- Whisper should hear nothing useful."""
    frames = b"".join(
        struct.pack(
            "<h", int(12000 * math.sin(2 * math.pi * freq * t / rate))
        )
        for t in range(int(seconds * rate))
    )
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(frames)
    return path


def _make_timeline(path):
    entries = [
        {"start": 0.0, "end": 2.0, "text": "比特幣今天站回四萬七千美元"},
        {"start": 2.0, "end": 4.0, "text": "交易所的幣其實不在你手上"},
    ]
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False)
    return entries


class EnvFlagTests(unittest.TestCase):
    def test_each_tool_can_be_switched_off(self):
        with patch.dict(os.environ, {"DCP_REMBG_ENABLED": "0"}):
            self.assertFalse(background_removal.is_enabled())
        with patch.dict(os.environ, {"DCP_UPSCALE_ENABLED": "off"}):
            self.assertFalse(upscale.is_enabled())
        with patch.dict(os.environ, {"DCP_OPENVERSE_ENABLED": "false"}):
            self.assertFalse(openverse_client.is_enabled())
        # Default is ON.
        for key in ("DCP_REMBG_ENABLED", "DCP_UPSCALE_ENABLED",
                    "DCP_OPENVERSE_ENABLED"):
            os.environ.pop(key, None)
        self.assertTrue(background_removal.is_enabled())
        self.assertTrue(upscale.is_enabled())
        self.assertTrue(openverse_client.is_enabled())


class BackgroundRemovalTests(unittest.TestCase):
    def test_disabled_returns_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _make_test_image(os.path.join(tmp, "in.png"))
            result = background_removal.remove_background(src, enabled=False)
            self.assertFalse(result["ok"])
            self.assertFalse(result["changed"])
            self.assertEqual(result["output"], src)
            self.assertEqual(result["reason"], "disabled")

    def test_missing_input_returns_original(self):
        result = background_removal.remove_background("/nonexistent/nope.png")
        self.assertFalse(result["ok"])
        self.assertFalse(result["changed"])

    @unittest.skipUnless(HAS_REMBG, "rembg not installed")
    def test_real_removal_small_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _make_test_image(os.path.join(tmp, "in.png"))
            out = os.path.join(tmp, "out.png")
            result = background_removal.remove_background(src, out)
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["changed"])
            self.assertEqual(result["engine"], "rembg")
            with Image.open(out) as image:
                self.assertEqual(image.mode, "RGBA")
                stats = background_removal.alpha_stats(image)
            self.assertGreater(stats["transparent"], 0)
            self.assertGreater(stats["opaque"], 0)
            self.assertLess(stats["semi_ratio"], 0.5)

    @unittest.skipUnless(HAS_REMBG, "rembg not installed")
    def test_cat_fur_edge_is_measured(self):
        """Run rembg on the real mascot image and report the edge quality.

        The verdict is recorded, not gated: a noisy fur edge means the step
        must be skippable per-image (it is -- enabled=False), not that the
        pipeline breaks.
        """
        cat = os.path.join(REPO_ROOT, "cat_single.png")
        self.assertTrue(os.path.exists(cat), "cat_single.png missing")
        with tempfile.TemporaryDirectory() as tmp:
            small = os.path.join(tmp, "cat_small.png")
            with Image.open(cat) as image:
                image.thumbnail((512, 512))
                image.save(small)
            out = os.path.join(tmp, "cat_out.png")
            result = background_removal.remove_background(small, out)
            print("[test] cat fur edge: %s" % result)
            self.assertIn("alpha", result)
            if result["alpha"] is not None:
                print("[test] cat semi-transparent ratio: %.3f"
                      % result["alpha"]["semi_ratio"])


class UpscaleTests(unittest.TestCase):
    def test_budget_cap_is_hard(self):
        budget = upscale.UpscaleBudget()
        self.assertTrue(budget.try_claim())
        self.assertTrue(budget.try_claim())
        self.assertTrue(budget.try_claim())
        self.assertFalse(budget.try_claim())

    def test_disabled_returns_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _make_test_image(os.path.join(tmp, "in.png"))
            result = upscale.upscale_image(src, enabled=False)
            self.assertFalse(result["ok"])
            self.assertEqual(result["reason"], "disabled")

    def test_not_eligible_when_not_full_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _make_test_image(os.path.join(tmp, "in.png"))
            result = upscale.upscale_image(src, full_frame=False)
            self.assertFalse(result["ok"])
            self.assertIn("not eligible", result["reason"])

    def test_pil_fallback_upscales_small_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _make_test_image(os.path.join(tmp, "in.png"), size=(320, 180))
            out = os.path.join(tmp, "out.png")
            result = upscale.upscale_image(src, out)
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["changed"])
            self.assertIn(result["engine"], ("realesrgan", "pil_lanczos"))
            with Image.open(out) as image:
                self.assertEqual(image.height, 1080)
            self.assertIsNotNone(result["artifact_score"])

    def test_budget_exhausted_returns_original(self):
        budget = upscale.UpscaleBudget()
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(3):
                src = _make_test_image(os.path.join(tmp, "in%d.png" % i),
                                       size=(320, 180))
                result = upscale.upscale_image(src, budget=budget)
                self.assertTrue(result["ok"], result)
            src = _make_test_image(os.path.join(tmp, "in3.png"), size=(320, 180))
            result = upscale.upscale_image(src, budget=budget)
            self.assertFalse(result["ok"])
            self.assertIn("budget", result["reason"])

    @unittest.skipUnless(HAS_REALESRGAN, "realesrgan not installed")
    def test_realesrgan_engine_used_when_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _make_test_image(os.path.join(tmp, "in.png"), size=(320, 180))
            out = os.path.join(tmp, "out.png")
            result = upscale.upscale_image(src, out)
            self.assertEqual(result["engine"], "realesrgan")

    def test_realesrgan_wiring_with_mock(self):
        """Prove the Real-ESRGAN code path (budget/engine/reporting) with a
        stand-in engine, without needing torch installed."""
        fake = Image.new("RGB", (640, 360), "blue")
        with tempfile.TemporaryDirectory() as tmp:
            src = _make_test_image(os.path.join(tmp, "in.png"), size=(320, 180))
            out = os.path.join(tmp, "out.png")
            with patch.object(
                upscale, "_upscale_realesrgan",
                return_value=(fake, None),
            ):
                result = upscale.upscale_image(src, out)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["engine"], "realesrgan")
            with Image.open(out) as image:
                self.assertEqual(image.height, 1080)


class WhisperCompareTests(unittest.TestCase):
    def test_matching_timeline_has_no_issues(self):
        segments = [
            {"start": 0.1, "end": 1.9, "text": "比特幣今天站回四萬七千美元"},
            {"start": 2.1, "end": 3.9, "text": "交易所的幣其實不在你手上"},
        ]
        timeline = [
            {"start": 0.0, "end": 2.0, "text": "比特幣今天站回四萬七千美元"},
            {"start": 2.0, "end": 4.0, "text": "交易所的幣其實不在你手上"},
        ]
        self.assertEqual(compare_timeline(segments, timeline), [])

    def test_drift_over_half_second_is_flagged(self):
        segments = [
            {"start": 1.0, "end": 2.9, "text": "比特幣今天站回四萬七千美元"},
        ]
        timeline = [
            {"start": 0.0, "end": 2.0, "text": "比特幣今天站回四萬七千美元"},
        ]
        issues = compare_timeline(segments, timeline)
        self.assertEqual([i["type"] for i in issues], ["drift"])

    def test_whole_sentence_difference_is_flagged(self):
        segments = [
            {"start": 0.1, "end": 1.9, "text": "今天天氣很好適合出去散步"},
        ]
        timeline = [
            {"start": 0.0, "end": 2.0, "text": "比特幣今天站回四萬七千美元"},
        ]
        issues = compare_timeline(segments, timeline)
        self.assertEqual([i["type"] for i in issues], ["content"])

    def test_single_word_difference_is_not_flagged(self):
        # A proper noun mis-heard as one different word must not flag.
        segments = [
            {"start": 0.1, "end": 1.9, "text": "比特幣今天站回四萬七千美元"},
        ]
        timeline = [
            {"start": 0.0, "end": 2.0, "text": "比特幣今天站回四萬七千美金"},
        ]
        self.assertEqual(compare_timeline(segments, timeline), [])

    def test_no_match_is_flagged(self):
        segments = [{"start": 10.0, "end": 11.0, "text": "別的內容"}]
        timeline = [
            {"start": 0.0, "end": 2.0, "text": "比特幣今天站回四萬七千美元"},
        ]
        issues = compare_timeline(segments, timeline)
        self.assertEqual([i["type"] for i in issues], ["no_match"])

    def test_merged_segment_with_word_timestamps(self):
        """Narration is continuous, so Whisper often merges sentences into
        one segment; word timestamps must keep per-sentence matching exact
        instead of false-flagging drift/content on every sentence."""
        segments = [{
            "start": 0.0, "end": 5.0,
            "text": "比特幣今天站回四萬七千美元交易所的幣其實不在你手上",
            "words": [
                {"start": 0.1, "end": 0.4, "word": "比特幣"},
                {"start": 0.5, "end": 0.8, "word": "今天"},
                {"start": 0.9, "end": 1.2, "word": "站回"},
                {"start": 1.3, "end": 1.6, "word": "四萬七千美元"},
                {"start": 2.6, "end": 2.9, "word": "交易所"},
                {"start": 3.0, "end": 3.3, "word": "的幣"},
                {"start": 3.4, "end": 3.7, "word": "其實"},
                {"start": 3.8, "end": 4.1, "word": "不在你手上"},
            ],
        }]
        timeline = [
            {"start": 0.0, "end": 2.5, "text": "比特幣今天站回四萬七千美元"},
            {"start": 2.5, "end": 5.1, "text": "交易所的幣其實不在你手上"},
        ]
        self.assertEqual(compare_timeline(segments, timeline), [])

    def test_script_never_fails_the_pipeline(self):
        """Missing audio / missing engine => skipped report, exit 0."""
        with tempfile.TemporaryDirectory() as tmp:
            timeline_path = os.path.join(tmp, "tl.json")
            _make_timeline(timeline_path)
            report_path = os.path.join(tmp, "report.json")
            code = whisper_main([
                "--audio", os.path.join(tmp, "missing.mp3"),
                "--timeline", timeline_path,
                "--output", report_path,
            ])
            self.assertEqual(code, 0)
            with open(report_path, encoding="utf-8") as handle:
                report = json.load(handle)
            self.assertEqual(report["status"], "skipped")

    @unittest.skipUnless(HAS_WHISPER, "no whisper engine installed")
    def test_real_whisper_runs_on_short_audio(self):
        """End-to-end run on a tone (no speech): the script must complete
        and write a well-formed report, not crash."""
        with tempfile.TemporaryDirectory() as tmp:
            audio = _make_tone_wav(os.path.join(tmp, "tone.wav"), seconds=3.0)
            timeline_path = os.path.join(tmp, "tl.json")
            _make_timeline(timeline_path)
            report_path = os.path.join(tmp, "report.json")
            code = whisper_main([
                "--audio", audio,
                "--timeline", timeline_path,
                "--model", "tiny",
                "--output", report_path,
            ])
            self.assertEqual(code, 0)
            with open(report_path, encoding="utf-8") as handle:
                report = json.load(handle)
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["checked"], 2)
            self.assertIsInstance(report["issues"], list)


class OpenverseTests(unittest.TestCase):
    def test_disabled_returns_empty(self):
        with patch.dict(os.environ, {"DCP_OPENVERSE_ENABLED": "0"}):
            self.assertEqual(openverse_client.search_images("bitcoin"), [])

    def test_bad_base_url_falls_back_cleanly(self):
        results = openverse_client.search_images(
            "bitcoin", base_url="https://127.0.0.1:9/v1/images/", timeout=3
        )
        self.assertEqual(results, [])

    def test_live_search_or_clean_fallback(self):
        """Live API if reachable; empty list (no exception) if not."""
        results = openverse_client.search_images("bitcoin", page_size=3)
        for item in results:
            self.assertTrue(item["url"])
            self.assertTrue(item["license"])
            self.assertIn("foreign_landing_url", item)

    def test_manifest_entry_records_source_and_license(self):
        entry = openverse_client.to_manifest_entry({
            "url": "https://example.com/a.jpg",
            "title": "Bitcoin",
            "creator": "Someone",
            "creator_url": "https://example.com/u",
            "license": "by",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "foreign_landing_url": "https://example.com/landing",
            "width": 640,
            "height": 480,
        }, "bitcoin")
        self.assertEqual(entry["source"], "openverse")
        self.assertEqual(entry["license"], "by")
        self.assertEqual(entry["url"], "https://example.com/a.jpg")
        self.assertEqual(entry["query"], "bitcoin")


if __name__ == "__main__":
    unittest.main()
