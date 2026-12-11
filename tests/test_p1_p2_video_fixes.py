"""P1/P2 video fixes for Run 48762566872 (checklist items 04-12).

Each test pins one acceptance criterion from
workspace/your_files/daily-crypto-video-fix-checklist/daily-crypto-video-fix-checklist.pdf.
Rendering itself still needs a real Chromium/ffmpeg run in GitHub Actions;
these tests pin the gates, thresholds and plumbing that the render relies on.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from media.visual_qa import (
    analyze_frame_samples,
    plan_still_breaks,
    profile_for_output,
    FRAME_BYTES,
)
from scripts.production_rules import visual_qa_rules


def _frames(values, width=160, height=90):
    frame_size = width * height * 3
    return b"".join(bytes([value]) * frame_size for value in values)


class StillRunTests(unittest.TestCase):
    """Item 04: still >15s warns; slides get a cut plan at 2:05/2:20-style points."""

    def test_main_still_warning_threshold_is_15_seconds(self):
        self.assertEqual(visual_qa_rules()["main_still_run_warning_seconds"], 15.0)
        self.assertEqual(
            profile_for_output("daily_main", "main")["still_run_warning_seconds"], 15.0
        )

    def test_frame_samples_list_every_still_run_with_timestamps(self):
        # 10 samples at 3s: frames 0-4 identical (12s still), frame 5 changes,
        # frames 6-8 identical (6s still). Longest run is 4 pairs = 12s.
        result = analyze_frame_samples(
            _frames([200, 200, 200, 200, 200, 50, 50, 50, 50]),
            sample_interval_seconds=3.0,
        )
        self.assertEqual(result["longest_still_run_samples"], 4)
        self.assertEqual(result["longest_still_run_start_seconds"], 0.0)
        self.assertEqual(result["longest_still_run_end_seconds"], 12.0)
        self.assertEqual(
            result["still_runs"],
            [
                {"start_seconds": 0.0, "end_seconds": 12.0, "duration_seconds": 12.0},
                {"start_seconds": 15.0, "end_seconds": 24.0, "duration_seconds": 9.0},
            ],
        )

    def test_plan_still_breaks_cuts_long_slides_every_15s(self):
        # Run 48762566872: a ~30s still stretch around 2:00-2:30.
        plan = plan_still_breaks([120.0], [30.0])
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["cut_seconds"], 135.0)
        self.assertEqual(plan[0]["kind"], "chart_closeup")
        # A 90s slide (one claim stretched too long) gets five alternating cuts.
        plan = plan_still_breaks([0.0], [90.0])
        self.assertEqual(
            [item["cut_offset_seconds"] for item in plan],
            [15.0, 30.0, 45.0, 60.0, 75.0],
        )
        self.assertEqual(
            [item["kind"] for item in plan],
            ["chart_closeup", "broll", "number_animation", "chart_closeup", "broll"],
        )
        self.assertEqual(plan_still_breaks([0.0], [10.0]), [])
        self.assertEqual(plan_still_breaks([0.0], [15.0]), [])


class BrollRelevanceTests(unittest.TestCase):
    """Item 05: stricter CLIP bar; >2 rejections in one episode need manual review."""

    def test_clip_thresholds_are_stricter(self):
        from media import broll_visual_relevance
        from media.broll_constants import VISUAL_ACCEPTANCE_THRESHOLD

        self.assertEqual(broll_visual_relevance.MIN_MEAN_SIMILARITY, 0.22)
        self.assertEqual(broll_visual_relevance.MIN_FRAME_SIMILARITY, 0.20)
        self.assertEqual(VISUAL_ACCEPTANCE_THRESHOLD, 0.22)

    def test_more_than_two_rejections_raises_over_limit_finding(self):
        from media.production_quality_audit import audit_production_quality

        scenes = [
            {"status": "rejected", "segment": 1, "timestamp_seconds": 69.3, "query": "a"},
            {"status": "rejected", "segment": 4, "timestamp_seconds": 238.6, "query": "b"},
            {"status": "rejected", "segment": 5, "timestamp_seconds": 327.8, "query": "c"},
            {"status": "rejected", "segment": 9, "timestamp_seconds": 638.4, "query": "d"},
        ]
        result = audit_production_quality(
            {"pipeline": "daily_main", "extra": {}},
            {
                "rendered_scene_relevance_qa": {
                    "status": "warning", "attempted": 4, "accepted": 0,
                    "rejected": 4, "unavailable": 0, "scenes": scenes,
                },
            },
            enable_asr=False,
        )
        codes = [item["code"] for item in result["findings"]]
        self.assertIn("scene_relevance_rejected_over_limit", codes)
        over_limit = next(
            item for item in result["findings"]
            if item["code"] == "scene_relevance_rejected_over_limit"
        )
        self.assertEqual(over_limit["details"]["rejected_count"], 4)
        self.assertEqual(
            over_limit["details"]["rejected_timestamps_seconds"],
            [69.3, 238.6, 327.8, 638.4],
        )

    def test_two_rejections_do_not_raise_over_limit_finding(self):
        from media.production_quality_audit import audit_production_quality

        result = audit_production_quality(
            {"pipeline": "daily_main", "extra": {}},
            {
                "rendered_scene_relevance_qa": {
                    "status": "warning", "attempted": 2, "accepted": 0,
                    "rejected": 2, "unavailable": 0,
                    "scenes": [
                        {"status": "rejected", "segment": 1, "timestamp_seconds": 69.3},
                        {"status": "rejected", "segment": 2, "timestamp_seconds": 120.0},
                    ],
                },
            },
            enable_asr=False,
        )
        codes = [item["code"] for item in result["findings"]]
        self.assertNotIn("scene_relevance_rejected_over_limit", codes)


class SlideDensityTests(unittest.TestCase):
    """Item 06: one claim per slide; at most 3 numbers visible at once."""

    def test_metric_cards_capped_at_three(self):
        from media.slide_design import normalize_slide_design

        design = normalize_slide_design({
            "layout_type": "metric_cards",
            "visual_elements": {"cards": [
                {"label": "BTC", "value": "$46,855"},
                {"label": "ETH", "value": "$3,000"},
                {"label": "SOL", "value": "$120"},
                {"label": "MVRV", "value": "1.8"},
            ]},
        })
        self.assertEqual(len(design["visual_elements"]["cards"]), 3)

    def test_density_audit_counts_visible_numbers(self):
        from media.slide_design import (
            audit_slide_density,
            count_visible_numbers,
            normalize_slide_design,
        )

        design = normalize_slide_design({
            "layout_type": "metric_cards",
            "visual_elements": {"cards": [
                {"label": "BTC", "value": "$46,855"},
                {"label": "ETH", "value": "$3,000"},
                {"label": "SOL", "value": "$120"},
            ]},
        })
        self.assertEqual(count_visible_numbers(design), 3)
        self.assertTrue(design["density_audit"]["passed"])
        crowded = {
            "visual_elements": {
                "quote": "BTC 46,855、ETH 3,000、SOL 120、MVRV 1.8",
                "supporting_points": [],
            },
        }
        audit = audit_slide_density(crowded)
        self.assertEqual(audit["number_count"], 4)
        self.assertFalse(audit["passed"])
        self.assertEqual(audit["action"], "split_slide_or_move_numbers_to_narration")

    def test_range_chart_numbers_do_not_count_toward_slide_number_cap(self):
        from media.slide_design import (
            audit_slide_density,
            count_visible_numbers,
        )

        # MVRV S4：4 個區間邊界本身就是教學內容，硬壓到 3 個會破壞內容；
        # 改走區間圖後，邊界數字在圖上（圖表軸線），不計入投影片文字數字上限。
        design = {
            "visual_elements": {
                "headline": "冷熱區間：低於 1、高於 3.5，各自代表什麼",
                "range_chart": {
                    "boundaries": [1, 2.4, 3.5],
                    "zones": [
                        {"label": "平均虧損"},
                        {"label": "溫和獲利"},
                        {"label": "獲利偏高"},
                        {"label": "極端獲利"},
                    ],
                },
            },
        }
        self.assertEqual(count_visible_numbers(design), 2)
        self.assertTrue(audit_slide_density(design)["passed"])


class ChapterTests(unittest.TestCase):
    """Item 07: chapters in publish_bundle.json, first chapter at 00:00."""

    def test_yt_chapters_start_at_00_00(self):
        from scripts.youtube_metadata import _generate_yt_chapters

        chapters = _generate_yt_chapters(
            "[SLIDE_1]比特幣供給結構正在變化\n[SLIDE_2]休眠地址開始重新活躍",
            ["供給結構", "休眠地址"],
            intro_duration=15.0,
        )
        self.assertEqual(chapters[0], "00:00 供給結構")
        self.assertTrue(chapters[1].startswith("00:"))

    def test_validate_chapters_requires_first_00_00_and_increasing(self):
        from youtube_uploader import validate_chapters

        valid = [
            "00:00 主題動畫片頭",
            "00:15 本集主題導讀",
            "01:30 比特幣現價",
            "15:00 片尾互動與推薦影片",
        ]
        self.assertEqual(validate_chapters(valid), valid)
        with self.assertRaises(ValueError):
            validate_chapters(["00:15 本集主題導讀", "01:30 比特幣現價", "02:00 結尾"])
        with self.assertRaises(ValueError):
            validate_chapters(["00:00 開頭", "00:15 中段"])
        with self.assertRaises(ValueError):
            validate_chapters(["00:00 開頭", "00:10 中段", "00:05 倒退"])
        with self.assertRaises(ValueError):
            validate_chapters(["00:00 SLIDE_1", "00:10 中段", "00:20 結尾"])

    def test_write_publish_bundle_always_includes_chapters(self):
        from youtube_uploader import write_publish_bundle

        chapters = [
            "00:00 主題動畫片頭",
            "00:15 本集主題導讀",
            "01:30 比特幣現價",
        ]
        with tempfile.TemporaryDirectory() as directory:
            bundle_path = os.path.join(directory, "publish_bundle.json")
            bundle = write_publish_bundle(
                "daily", "daily_main.mp4", None, "daily_thumb.jpg",
                "標題", "說明", "短標題", "短說明", ["BTC"], "留言",
                bundle_path=bundle_path, chapters=chapters,
            )
            self.assertEqual(bundle["chapters"], chapters)
            with open(bundle_path, encoding="utf-8") as handle:
                stored = json.load(handle)
            self.assertEqual(stored["chapters"], chapters)
            # No chapters given: the field still exists (empty), never missing.
            empty = write_publish_bundle(
                "daily", "daily_main.mp4", None, "daily_thumb.jpg",
                "標題", "說明", "短標題", "短說明", ["BTC"], "留言",
                bundle_path=bundle_path,
            )
            self.assertEqual(empty["chapters"], [])


class BrightnessTests(unittest.TestCase):
    """Item 08: luma floors warn on dark footage; chart lines are thicker/brighter."""

    def test_dark_frames_warn_on_luma_floors(self):
        self.assertEqual(visual_qa_rules()["luma_average_floor"], 40.0)
        self.assertEqual(visual_qa_rules()["luma_minimum_floor"], 10.0)
        dark = analyze_frame_samples(_frames([5, 5, 5, 5]), sample_interval_seconds=3.0)
        codes = [item["code"] for item in dark["warnings"]]
        self.assertIn("low_average_luma", codes)
        self.assertIn("low_minimum_luma", codes)
        self.assertLess(dark["average_luma"], 40.0)
        bright = analyze_frame_samples(
            _frames([200, 200, 200, 200]), sample_interval_seconds=3.0
        )
        codes = [item["code"] for item in bright["warnings"]]
        self.assertNotIn("low_average_luma", codes)
        self.assertNotIn("low_minimum_luma", codes)

    def test_single_isolated_dark_frame_is_observation_not_warning(self):
        result = analyze_frame_samples(
            _frames([200, 200, 5, 200]), sample_interval_seconds=3.0
        )
        codes = [item["code"] for item in result["warnings"]]
        self.assertNotIn("low_minimum_luma", codes)
        self.assertIn(
            "isolated_low_luma_frame",
            [item["code"] for item in result["observations"]],
        )

    def test_mini_story_canvas_and_native_fallback_meet_luma_floor(self):
        """Mini Story slide canvas + native B-roll fallback must clear the
        same average-luma floor (40) as the daily video; MVRV measured 23.6
        because both surfaces were near-black (#080b12 / #07101f)."""
        from broll_engine import NATIVE_FALLBACK_BASE_COLOR
        from media.slide_overlay_plan import CANVAS_FILL

        def luma(hex_color):
            value = hex_color.lstrip("#")
            red, green, blue = (int(value[i:i + 2], 16) for i in (0, 2, 4))
            return 0.2126 * red + 0.7152 * green + 0.0722 * blue

        self.assertGreaterEqual(luma(CANVAS_FILL), 40.0)
        self.assertGreaterEqual(luma(NATIVE_FALLBACK_BASE_COLOR), 40.0)
        self.assertEqual(CANVAS_FILL, NATIVE_FALLBACK_BASE_COLOR)

    def test_slide_panels_are_lightened_to_the_luma_floor_family(self):
        """The slide surfaces that cover most of the frame (.frame, .ticker,
        chart panel, .broll-bg) must use the same light #1a2c47 family as
        the canvas; the previous run measured slide frames at ~23 luma
        because these panels stayed near-black while only the stage
        background had been lightened. Accent gradient tints (red/green/
        purple first stops) are intentionally coloured and exempt."""
        import re
        from pathlib import Path

        css = Path("media/slide_renderer.py").read_text(encoding="utf-8")

        def luma(color):
            red, green, blue = (int(part) for part in color.split(",")[:3])
            return 0.2126 * red + 0.7152 * green + 0.0722 * blue

        # No near-black base colour may remain in the slide surfaces.
        self.assertNotIn("rgba(15, 23, 42", css)
        self.assertNotIn("rgba(15,23,42", css)
        self.assertNotIn("rgba(11,17,32", css)
        self.assertNotIn("rgba(9,13,24", css)
        self.assertNotIn("#050914", css)
        # The dominant surfaces must each clear the 40 floor.
        for selector in (".frame", ".ticker", ".editorial-chart-panel"):
            match = re.search(
                re.escape(selector) + r"\s*\{[^}]*?background:\s*rgba\(([^)]+)\)",
                css,
            )
            self.assertIsNotNone(match, selector)
            self.assertGreaterEqual(luma(match.group(1)), 40.0, selector)
        self.assertIn("background: #1a2c47;", css)

    def test_chart_lines_are_thickened(self):
        import inspect

        import chart_maker

        source = inspect.getsource(chart_maker)
        self.assertIn("linewidth=3.6", source)
        self.assertIn("linewidth=2.4", source)
        self.assertIn("linewidth=2.0", source)
        self.assertNotIn("linewidth=3.0", source)


class FontFloorTests(unittest.TestCase):
    """Item 09: body text floor 42px; trim copy instead of shrinking; 480p preview."""

    def test_body_font_floor_is_42px(self):
        from media.slide_design import (
            MIN_BODY_FONT_PX,
            MIN_TITLE_FONT_PX,
            audit_body_font_floor,
        )

        self.assertEqual(MIN_BODY_FONT_PX, 42)
        self.assertEqual(MIN_TITLE_FONT_PX, 48)
        violations = audit_body_font_floor([("body", 36), ("body", 42), ("title", 58)])
        self.assertEqual(len(violations), 1)
        self.assertEqual(violations[0]["role"], "body")
        self.assertEqual(violations[0]["font_size_px"], 36)
        self.assertEqual(violations[0]["action"], "trim_copy_do_not_shrink")
        self.assertEqual(audit_body_font_floor([("body", 42), ("title", 48)]), [])

    def test_slide_capture_enforces_42px_body_floor_and_480p_preview(self):
        import inspect

        import media.slide_capture as slide_capture

        source = inspect.getsource(slide_capture)
        self.assertIn("Math.max(42,innerHeight*0.039)", source)
        self.assertIn("Math.max(48,innerHeight*0.045)", source)
        self.assertIn("mobile_preview_480p", source)
        self.assertNotIn("Math.max(22,innerHeight*0.022)", source)


class LedgerLinkTests(unittest.TestCase):
    """Item 10: is.gd 404 replaced; publish validates links return HTTP 200."""

    def test_ledger_url_is_the_live_github_project_page(self):
        from youtube_uploader import LEDGER_URL

        self.assertEqual(
            LEDGER_URL, "https://github.com/mohjj0206/daily-crypto-podcast"
        )

    def test_no_live_code_references_the_dead_short_link(self):
        import inspect

        import build_and_upload
        import youtube_uploader

        for module in (build_and_upload, youtube_uploader):
            source = inspect.getsource(module)
            live_lines = [
                line for line in source.splitlines()
                if "is.gd" in line and not line.strip().startswith("#")
            ]
            self.assertEqual(live_lines, [], module.__name__)

    def test_minimal_story_and_preview_paths_use_ledger_url(self):
        # build_minimal_story / build_special_topic / publish_preview_to_youtube
        # cannot be imported in the syntax env (optional deps), so check source
        # text directly. They previously hardcoded the dead is.gd short link
        # instead of youtube_uploader.LEDGER_URL (MVRV run 48814147393 CTA 404).
        from pathlib import Path

        repo_root = Path(__file__).resolve().parent.parent
        for name in (
            "build_minimal_story.py",
            "build_special_topic.py",
            "publish_preview_to_youtube.py",
        ):
            source = (repo_root / name).read_text(encoding="utf-8")
            live_lines = [
                line for line in source.splitlines()
                if "is.gd" in line and not line.strip().startswith("#")
            ]
            self.assertEqual(live_lines, [], name)

    def test_engagement_comment_uses_ledger_url(self):
        from youtube_uploader import _build_engagement_comment, LEDGER_URL

        comment = _build_engagement_comment(46855, -2.05, 5, True)
        self.assertIn(LEDGER_URL, comment)
        self.assertNotIn("is.gd", comment)

    def test_validate_external_links_reports_status(self):
        import urllib.error

        from youtube_uploader import require_external_links_ok, validate_external_links

        class FakeResponse:
            def __init__(self, status, url):
                self.status = status
                self._url = url

            def geturl(self):
                return self._url

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class FakeOpener:
            def __init__(self, mode):
                self.mode = mode

            def open(self, request, timeout=None):
                if self.mode == "ok":
                    return FakeResponse(200, request.full_url)
                raise urllib.error.HTTPError(
                    request.full_url, 404, "Not Found", None, None
                )

        results = validate_external_links(
            ["https://github.com/mohjj0206/daily-crypto-podcast"],
            opener=FakeOpener("ok"),
        )
        self.assertEqual(results[0]["status"], 200)
        self.assertTrue(results[0]["ok"])
        results = validate_external_links(
            ["https://is.gd/2JOYTF"], opener=FakeOpener("404")
        )
        self.assertEqual(results[0]["status"], 404)
        self.assertFalse(results[0]["ok"])
        with self.assertRaises(RuntimeError):
            require_external_links_ok(
                ["https://is.gd/2JOYTF"], opener=FakeOpener("404")
            )


class ReleaseNotesTests(unittest.TestCase):
    """Item 11: Release notes always carry the current run id, with real newlines."""

    def test_build_release_notes_uses_current_run_and_real_newlines(self):
        from scripts.publish_preview_release import build_release_notes

        notes = build_release_notes("daily", env={
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": "mohjj0206/daily-crypto-podcast",
            "GITHUB_RUN_ID": "48762566872",
            "GITHUB_SHA": "abc123",
        })
        self.assertIn("actions/runs/48762566872", notes)
        self.assertNotIn("46635572263", notes)
        self.assertNotIn("\\n", notes)
        self.assertIn("\n", notes)
        self.assertTrue(notes.startswith("Pipeline: daily\n"))

    def test_existing_release_gets_notes_updated_not_left_stale(self):
        import subprocess
        from pathlib import Path
        from unittest import mock

        from scripts.publish_preview_release import publish_preview_release

        calls = []

        def runner(command, **kwargs):
            calls.append(command)
            if command[:3] == ["gh", "release", "view"]:
                return subprocess.CompletedProcess(command, 0, "", "")
            return subprocess.CompletedProcess(command, 0, "ok", "")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "daily_main.mp4").write_text("main", encoding="utf-8")
            result = publish_preview_release(
                "daily",
                root=root,
                env={
                    "GITHUB_SERVER_URL": "https://github.com",
                    "GITHUB_REPOSITORY": "mohjj0206/daily-crypto-podcast",
                    "GITHUB_RUN_ID": "999999",
                    "GITHUB_SHA": "def456",
                },
                runner=runner,
                uploader=mock.Mock(return_value=0),
            )
        self.assertEqual(result, 0)
        edit_calls = [call for call in calls if call[:3] == ["gh", "release", "edit"]]
        self.assertEqual(len(edit_calls), 1)
        self.assertEqual(edit_calls[0][3], "latest-preview-daily")
        notes = edit_calls[0][edit_calls[0].index("--notes") + 1]
        self.assertIn("actions/runs/999999", notes)
        self.assertNotIn("\\n", notes)


class EndingCtaTests(unittest.TestCase):
    """Item 11: the episode must end with an outro + subscribe CTA, verified."""

    def test_ending_cta_passes_with_outro_evidence(self):
        from media.production_quality_audit import check_ending_cta

        result = check_ending_cta({
            "extra": {"ending": {
                "outro_duration_seconds": 12.0,
                "closing_chapter": "片尾互動與推薦影片",
                "outro_cta": "感謝收聽《幣看深潛》｜別忘了按讚、訂閱、開啟小鈴鐺！",
            }},
        })
        self.assertEqual(result["status"], "passed")

    def test_ending_cta_is_not_checked_without_evidence(self):
        from media.production_quality_audit import audit_production_quality, check_ending_cta

        result = check_ending_cta({"extra": {}})
        self.assertEqual(result["status"], "not_checked")
        self.assertIn("outro_duration_seconds", result["missing"])
        self.assertIn("outro_cta_subscribe", result["missing"])
        audit = audit_production_quality(
            {"pipeline": "daily_main", "extra": {}},
            {},
            enable_asr=False,
        )
        self.assertEqual(audit["dimensions"]["ending_cta"]["status"], "not_checked")
        self.assertIn(
            "ending_cta_unverified",
            [item["code"] for item in audit["findings"]],
        )

    def test_outro_frame_default_cta_contains_subscribe(self):
        from media.branding import ENDING_CTA_TITLE, create_outro_frame

        self.assertIn("訂閱", ENDING_CTA_TITLE)
        self.assertIn("按讚", ENDING_CTA_TITLE)
        import inspect

        self.assertIn("ENDING_CTA_TITLE", inspect.getsource(create_outro_frame))

    def test_outro_frame_draws_ledger_url_below_subtitle(self):
        from PIL import Image

        import media_engine
        from media.branding import create_outro_frame

        with tempfile.TemporaryDirectory() as directory:
            with_url = os.path.join(directory, "with_url.png")
            without_url = os.path.join(directory, "without_url.png")
            create_outro_frame(
                480, 270, media_engine.get_system_font_path,
                media_engine.wrap_by_width,
                url="https://github.com/mohjj0206/daily-crypto-podcast",
                output_path=with_url,
            )
            create_outro_frame(
                480, 270, media_engine.get_system_font_path,
                media_engine.wrap_by_width,
                output_path=without_url,
            )

            def url_band_lit_pixels(path):
                with Image.open(path) as image:
                    pixels = image.convert("RGB")
                    # URL 帶：y=820*scale（scale=0.25 → 205），取中段避開邊框。
                    lit = 0
                    for y in range(200, 232):
                        for x in range(100, 381, 2):
                            r, g, b = pixels.getpixel((x, y))
                            if b > 120 and (r + g + b) > 250:
                                lit += 1
                    return lit

            self.assertGreater(url_band_lit_pixels(with_url), 20)
            self.assertEqual(url_band_lit_pixels(without_url), 0)

    def test_mini_story_outro_frame_passes_ledger_url(self):
        import inspect

        import build_minimal_story

        source = inspect.getsource(build_minimal_story)
        self.assertIn(
            "media_engine.create_outro_frame(url=youtube_uploader.LEDGER_URL)",
            source,
        )


class AudioQaTests(unittest.TestCase):
    """Item 12: loudness -14 LUFS±1, true peak, silence gaps, subtitle track."""

    def test_loudness_targets_are_minus_14_lufs(self):
        from media.audio import (
            LOUDNESS_TOLERANCE_LUFS,
            TARGET_LOUDNESS_LUFS,
            TRUE_PEAK_CEILING_DBFS,
        )

        self.assertEqual(TARGET_LOUDNESS_LUFS, -14.0)
        self.assertEqual(LOUDNESS_TOLERANCE_LUFS, 1.0)
        self.assertEqual(TRUE_PEAK_CEILING_DBFS, -1.0)

    def test_normalize_audio_loudness_brings_quiet_tone_to_minus_14_lufs(self):
        """Two-pass loudnorm: a -40 LUFS tone lands at -14±1 without clipping.

        A plain volume gain would clip (the old MVRV mix measured -20 LUFS
        with true peak already -1.6 dBTP), so normalization must measure
        first and apply loudnorm with a true-peak ceiling.
        """
        import subprocess

        from media.audio import (
            measure_audio_loudness,
            normalize_audio_loudness,
        )

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "quiet.mp3")
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                 "-i", "sine=frequency=440:duration=6",
                 "-af", "volume=0.12", path],
                check=True,
            )
            before = measure_audio_loudness(path)
            self.assertEqual(before["status"], "ok")
            self.assertLess(before["integrated_loudness_lufs"], -20.0)
            measured = normalize_audio_loudness(path)
            self.assertAlmostEqual(measured, -40.65, delta=2.0)
            after = measure_audio_loudness(path)
            self.assertEqual(after["status"], "ok")
            self.assertAlmostEqual(
                after["integrated_loudness_lufs"], -14.0, delta=1.0
            )
            self.assertLessEqual(after["true_peak_dbfs"], -1.0)

    def test_manual_listening_list_covers_opening_still_segment_and_ending(self):
        from media.audio import MANUAL_AUDIO_REVIEW

        joined = "\n".join(MANUAL_AUDIO_REVIEW)
        self.assertIn("開頭 30 秒", joined)
        self.assertIn("2:00-2:30", joined)
        self.assertIn("結尾 30 秒", joined)

    def test_subtitle_track_check_counts_events_and_coverage(self):
        from media.audio import check_subtitle_track

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "subs.srt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "1\n00:00:01,000 --> 00:00:04,000\n你好\n\n"
                    "2\n00:00:05,000 --> 00:00:09,000\n世界\n"
                )
            result = check_subtitle_track(path, duration_seconds=10.0)
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["event_count"], 2)
            self.assertEqual(result["coverage_seconds"], 7.0)
            self.assertEqual(result["coverage_ratio"], 0.7)
            missing = check_subtitle_track(os.path.join(directory, "nope.srt"))
            self.assertEqual(missing["status"], "missing")
            no_path = check_subtitle_track(None)
            self.assertEqual(no_path["status"], "not_checked")

    def test_ass_to_srt_strips_override_tags_and_converts_times(self):
        from media.audio import convert_ass_to_srt, parse_ass_events

        ass_text = (
            "[Script Info]\nScriptType: v4.00+\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.50,0:00:04.20,Main,,0,0,0,,{\\an2\\q2\\pos(960,1020)}你好，世界\n"
            "Dialogue: 0,0:00:05.00,0:00:09.00,Main,,0,0,0,,{\\an2}第二行{\\i1}重點{\\i0}\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            ass_path = os.path.join(directory, "subs.ass")
            srt_path = os.path.join(directory, "subs.srt")
            with open(ass_path, "w", encoding="utf-8") as handle:
                handle.write(ass_text)
            events = parse_ass_events(ass_path)
            self.assertEqual(
                events,
                [(1.5, 4.2, "你好，世界"), (5.0, 9.0, "第二行重點")],
            )
            self.assertEqual(convert_ass_to_srt(ass_path, srt_path), 2)
            with open(srt_path, encoding="utf-8") as handle:
                srt_text = handle.read()
            self.assertIn("00:00:01,500 --> 00:00:04,200", srt_text)
            self.assertIn("00:00:05,000 --> 00:00:09,000", srt_text)
            self.assertNotIn("{\\an2", srt_text)

    def test_embed_subtitle_track_muxes_mov_text_without_reencoding(self):
        import json
        import shutil
        import subprocess

        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg/ffprobe 不可用，跳過真實混流測試")
        from media.audio import embed_subtitle_track, probe_embedded_subtitle_streams

        with tempfile.TemporaryDirectory() as directory:
            video_path = os.path.join(directory, "clip.mp4")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi",
                    "-i", "testsrc=duration=2:size=320x240:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", video_path,
                ],
                capture_output=True, check=True, timeout=120,
            )
            ass_path = os.path.join(directory, "subs.ass")
            with open(ass_path, "w", encoding="utf-8") as handle:
                handle.write(
                    "[Events]\n"
                    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                    "Dialogue: 0,0:00:00.10,0:00:01.00,Main,,0,0,0,,第一行\n"
                    "Dialogue: 0,0:00:01.10,0:00:01.90,Main,,0,0,0,,第二行\n"
                )
            result = embed_subtitle_track(video_path, ass_path)
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual(result["event_count"], 2)
            self.assertEqual(result["embedded_stream_count"], 1)
            self.assertEqual(result["embedded_codecs"], ["mov_text"])
            probe = probe_embedded_subtitle_streams(video_path)
            self.assertEqual(len(probe["streams"]), 1)
            self.assertEqual(probe["streams"][0]["codec_name"], "mov_text")
            self.assertEqual(probe["streams"][0]["language"], "zho")
            # 影音軌原樣保留（stream copy，不重編碼）。
            full = subprocess.run(
                ["ffprobe", "-v", "quiet", "-show_streams", "-of", "json", video_path],
                capture_output=True, text=True, check=True, timeout=60,
            )
            codecs = {
                stream["codec_type"]: stream["codec_name"]
                for stream in json.loads(full.stdout)["streams"]
            }
            self.assertEqual(codecs["video"], "h264")
            self.assertEqual(codecs["audio"], "aac")
            self.assertEqual(codecs["subtitle"], "mov_text")

    def test_audio_qa_reports_embedded_subtitle_track(self):
        from media.audio import audit_audio_qa

        fake_loudness = {
            "status": "ok", "integrated_loudness_lufs": -14.0,
            "true_peak_dbfs": -2.0, "reason": None,
        }
        with patch("media.audio.measure_audio_loudness", return_value=fake_loudness), \
                patch("media.audio.detect_silence_gaps",
                      return_value={"status": "ok", "gaps": [], "reason": None}), \
                patch("media.audio._probe_media", return_value={}), \
                patch("media.audio._probe_duration_seconds", return_value=60.0), \
                patch("media.audio._probe_video_stream",
                      return_value={"width": 1920, "height": 1080, "fps": 30.0}), \
                patch("media.audio.probe_embedded_subtitle_streams",
                      return_value={"streams": [{"index": 2, "codec_name": "mov_text", "language": "zh"}], "reason": None}):
            result = audit_audio_qa("/tmp/fake.mp4")
        self.assertEqual(result["status"], "passed")
        self.assertTrue(result["subtitle_track"]["embedded"])
        self.assertEqual(result["subtitle_track"]["embedded_stream_count"], 1)
        self.assertEqual(result["subtitle_track"]["embedded_codecs"], ["mov_text"])
        self.assertNotIn(
            "subtitle_track_missing",
            [item["code"] for item in result["findings"]],
        )

    def test_mini_story_muxes_subtitles_into_main_and_shorts(self):
        import inspect

        import build_minimal_story

        source = inspect.getsource(build_minimal_story)
        self.assertIn('embed_subtitle_track("story_main.mp4", ass_path)', source)
        self.assertIn('embed_subtitle_track("story_short.mp4", short_ass_path)', source)

    def test_audio_qa_without_media_is_not_checked_not_passed(self):
        from media.audio import audit_audio_qa

        result = audit_audio_qa("/nonexistent/output.mp4")
        self.assertEqual(result["status"], "not_checked")
        self.assertIn("開頭 30 秒", "\n".join(result["manual_review_required"]))

    def test_audio_qa_flags_loudness_out_of_range(self):
        from media.audio import audit_audio_qa

        fake_loudness = {
            "status": "ok", "integrated_loudness_lufs": -20.0,
            "true_peak_dbfs": -0.5, "reason": None,
        }
        with patch("media.audio.measure_audio_loudness", return_value=fake_loudness), \
                patch("media.audio.detect_silence_gaps",
                      return_value={"status": "ok", "gaps": [], "reason": None}), \
                patch("media.audio._probe_media", return_value={}), \
                patch("media.audio._probe_duration_seconds", return_value=60.0), \
                patch("media.audio._probe_video_stream",
                      return_value={"width": 1920, "height": 1080, "fps": 30.0}):
            result = audit_audio_qa("/tmp/fake.mp4")
        self.assertEqual(result["status"], "warning")
        codes = [item["code"] for item in result["findings"]]
        self.assertIn("loudness_out_of_range", codes)

    def test_audio_qa_flags_unexpected_silence_gap(self):
        from media.audio import audit_audio_qa

        fake_loudness = {
            "status": "ok", "integrated_loudness_lufs": -14.0,
            "true_peak_dbfs": -2.0, "reason": None,
        }
        gaps = [
            {"start_seconds": 125.0, "end_seconds": 150.0, "duration_seconds": 25.0},
        ]
        with patch("media.audio.measure_audio_loudness", return_value=fake_loudness), \
                patch("media.audio.detect_silence_gaps",
                      return_value={"status": "ok", "gaps": gaps, "reason": None}), \
                patch("media.audio._probe_media", return_value={}), \
                patch("media.audio._probe_duration_seconds", return_value=921.0), \
                patch("media.audio._probe_video_stream",
                      return_value={"width": 1920, "height": 1080, "fps": 30.0}):
            result = audit_audio_qa("/tmp/fake.mp4")
        self.assertEqual(result["status"], "warning")
        self.assertEqual(len(result["silence"]["unexpected_gaps"]), 1)
        self.assertEqual(
            result["silence"]["unexpected_gaps"][0]["start_seconds"], 125.0
        )

    def test_orchestrator_records_audio_qa_and_manual_review_stage(self):
        import json

        from scripts.orchestrator import update_production_qa_report

        fake_qa = {
            "status": "warning",
            "loudness": {"integrated_loudness_lufs": -14.2},
            "silence": {"unexpected_gaps": []},
            "findings": [{"code": "silence_gap", "message": "測試靜音", "start_seconds": 125.0}],
            "manual_review_required": ["開頭 30 秒試聽"],
        }
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = os.path.join(directory, "manifest.json")
            report_path = os.path.join(directory, "qa.json")
            integrity_path = os.path.join(directory, "integrity.json")
            with open(manifest_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "pipeline": "daily_main",
                    "output_validation": {
                        "main": {
                            "status": "passed", "duration_seconds": 90.0,
                            "path": os.path.join(directory, "daily_main.mp4"),
                        },
                    },
                }, handle)
            with open(integrity_path, "w", encoding="utf-8") as handle:
                json.dump({}, handle)
            with patch("media.audio.audit_audio_qa", return_value=fake_qa):
                report = update_production_qa_report(
                    manifest_path, output_path=report_path,
                    integrity_path=integrity_path,
                )
        self.assertEqual(report["audio_qa"]["status"], "warning")
        self.assertEqual(report["manual_review_required"], ["開頭 30 秒試聽"])
        self.assertIn(
            "manual_audio_review", [stage["name"] for stage in report["stages"]]
        )
        stage = next(
            item for item in report["stages"]
            if item["name"] == "manual_audio_review"
        )
        self.assertEqual(stage["status"], "pending_manual_review")
        self.assertIn(
            "silence_gap", [item["code"] for item in report["warnings"]]
        )
        # Advisory only: audio warnings must not flip publish_ready.
        self.assertTrue(report["publish_ready"])


if __name__ == "__main__":
    unittest.main()
