"""Mo 2026-12-22 12:28 嚴格審查鐵則回歸測試。

教訓形狀：新手第 4 堂旁白宣稱「畫面這張是 MAX 官網交易頁的真實
截圖」，assets.json 該幕素材卻是 Pixabay library stock
（media_source=library、provider=Pixabay）。本測試鎖死：
宣稱真實截圖但素材非 official_screenshot 擋、證據清單缺失擋
publish_ready、QA not_checked 不得 publish、抽幀量測不算驗證。
"""
import json
import os
import tempfile
import unittest
from unittest import mock

from media.strict_review_gate import (
    bundle_block_reasons, claims_real_screenshot, enforce_strict_review_gate,
    evidence_reasons, scene_claim_reasons)
from scripts.orchestrator import require_publish_ready, update_production_qa_report

GOOD_EVIDENCE = {
    "schema_version": 1,
    "reviewer": "test",
    "review_method": "full_watch_listen",
    "watched_entire_video": True,
    "listened_entire_video": True,
    "scenes": [{
        "scene": 1, "time": "00:00-00:12",
        "claim": "畫面這張是官方入金教學頁的真實截圖",
        "actual_visual": "MAX 官方入金教學頁截圖，標題與步驟可辨識",
        "screenshot_evidence": "evidence/scene01.png",
        "passed": True,
    }],
    # 字幕完整呈現閘門（Mo 2026-12-25）：bundle 公開複核字幕
    # 證據，合格夾具須帶 subtitle_evidence（逐幕字幕＋保留區
    # 幾何＋每 10 秒抽幀核對），缺了公開 fail-closed。
    "subtitle_evidence": {
        "duration_seconds": 12,
        "frame_width": 1920, "frame_height": 1080,
        "scenes": [{
            "scene": 1, "start_seconds": 0, "end_seconds": 12,
            "narration_text": "畫面這張是官方入金教學頁的真實截圖",
            "subtitle_text": "畫面這張是官方入金教學頁的真實截圖",
            "emphasis": False,
            "subtitle_bbox": [0.2, 0.85, 0.8, 0.93],
            "font_size_px": 48, "line_count": 1,
            "occluders": {"logo": [0.92, 0.02, 0.98, 0.08]},
        }],
        "frame_checks": [{
            "time_seconds": 5, "frame": "evidence/t0005.jpg",
            "subtitle_visible": True, "subtitle_readable": True,
            "subtitle_occluded": False,
        }],
    },
}

# 第 4 堂教訓形狀：宣稱真實截圖，素材是 library stock。
LESSON4_STOCK_SCENE = {
    "id": "beginner4_donor_42",
    "anchor_text": "畫面這張是ＭＡＸ官網交易頁的真實截圖。",
    "media_source": "library",
    "library_metadata": {"provider": "Pixabay"},
}
OFFICIAL_SCENE = {
    "id": "beginner4_official_trade",
    "anchor_text": "畫面這張是ＭＡＸ官網交易頁的真實截圖。",
    "source_category": "official_screenshot",
    "file": "assets/official_trade.png",
}


class ClaimVsVisualTests(unittest.TestCase):
    def test_lesson4_stock_claiming_real_screenshot_blocked(self):
        reasons = scene_claim_reasons([LESSON4_STOCK_SCENE], "tutorial")
        self.assertEqual(len(reasons), 1)
        self.assertIn("claim_vs_visual_mismatch", reasons[0])
        self.assertIn("pixabay", reasons[0])

    def test_official_screenshot_category_passes(self):
        self.assertEqual(scene_claim_reasons([OFFICIAL_SCENE]), [])

    def test_unmarked_category_blocked(self):
        scene = {"anchor_text": "畫面是官方畫面。", "file": "x.png"}
        self.assertTrue(scene_claim_reasons([scene]))

    def test_no_claim_no_block(self):
        scene = {"anchor_text": "先看這張示意圖。", "media_source": "library"}
        self.assertEqual(scene_claim_reasons([scene]), [])

    def test_negated_claim_not_a_claim(self):
        self.assertFalse(claims_real_screenshot("這不是真實截圖，只是示意。"))
        self.assertTrue(claims_real_screenshot("畫面這張是官方真實截圖。"))

    def test_rule_text_in_research_notes_not_scanned(self):
        scene = {"anchor_text": "講解入金步驟。",
                 "research_notes": "概念素材不得冒充真實截圖",
                 "media_source": "library"}
        self.assertEqual(scene_claim_reasons([scene]), [])


class EvidenceChecklistTests(unittest.TestCase):
    def test_missing_evidence_blocked(self):
        self.assertIn("strict_review_evidence_missing",
                      evidence_reasons(None)[0])
        self.assertTrue(evidence_reasons({}))
        self.assertTrue(evidence_reasons("/nonexistent/evidence.json"))

    def test_good_evidence_passes(self):
        self.assertEqual(evidence_reasons(GOOD_EVIDENCE), [])

    def test_frame_sampling_is_not_review(self):
        bad = dict(GOOD_EVIDENCE, review_method="frame_sampling")
        self.assertTrue(any("not_full_watch_listen" in r
                            for r in evidence_reasons(bad)))

    def test_incomplete_and_failed_scenes_blocked(self):
        bad = json.loads(json.dumps(GOOD_EVIDENCE))
        bad["scenes"][0].pop("screenshot_evidence")
        bad["scenes"][0]["passed"] = False
        reasons = evidence_reasons(bad)
        self.assertTrue(any("scene_incomplete" in r for r in reasons))
        self.assertTrue(any("scene_failed" in r for r in reasons))

    def test_bundle_public_fail_closed_unlisted_passes(self):
        self.assertTrue(bundle_block_reasons({}, "public"))
        self.assertEqual(bundle_block_reasons({}, "unlisted"), [])
        self.assertEqual(bundle_block_reasons(
            {"strict_review_evidence": GOOD_EVIDENCE,
             "scene_claims": [OFFICIAL_SCENE]}, "public"), [])
        self.assertTrue(bundle_block_reasons(
            {"strict_review_evidence": GOOD_EVIDENCE,
             "scene_claims": [LESSON4_STOCK_SCENE]}, "public"))

    def test_enforce_claim_mismatch_blocks_even_unlisted(self):
        with self.assertRaises(RuntimeError):
            enforce_strict_review_gate(
                [LESSON4_STOCK_SCENE], GOOD_EVIDENCE,
                pipeline="tutorial", privacy="unlisted")
        # 證據缺失：不公開驗收警告放行，公開擋。
        self.assertTrue(enforce_strict_review_gate(
            [], None, pipeline="daily", privacy="unlisted"))
        with self.assertRaises(RuntimeError):
            enforce_strict_review_gate(
                [], None, pipeline="daily", privacy="public")


def _write_manifest(directory, manifest):
    path = os.path.join(directory, "manifest.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False)
    return path


def _clean_manifest(**extra):
    manifest = {
        "pipeline": "daily_main",
        "output_validation": {"main": {"status": "passed",
                                       "duration_seconds": 90}},
    }
    manifest.update(extra)
    return manifest


class OrchestratorGateTests(unittest.TestCase):
    def test_missing_evidence_blocks_publish_ready(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            report = update_production_qa_report(
                _write_manifest(directory, _clean_manifest()),
                output_path=report_path,
                integrity_path=os.path.join(directory, "missing.json"))
            self.assertFalse(report["publish_ready"])
            codes = [f["code"] for f in report["hard_failures"]]
            self.assertIn("strict_review_evidence_missing", codes)
            with self.assertRaises(RuntimeError):
                require_publish_ready(report_path, pipeline="daily")

    def test_evidence_present_publish_ready(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            report = update_production_qa_report(
                _write_manifest(directory, _clean_manifest(
                    strict_review_evidence=GOOD_EVIDENCE,
                    scene_claims=[OFFICIAL_SCENE])),
                output_path=report_path,
                integrity_path=os.path.join(directory, "missing.json"))
            self.assertTrue(report["publish_ready"], report["hard_failures"])
            require_publish_ready(report_path, pipeline="daily")

    def test_claim_mismatch_blocks_even_with_evidence_and_test_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            report = update_production_qa_report(
                _write_manifest(directory, _clean_manifest(
                    strict_review_evidence=GOOD_EVIDENCE,
                    scene_claims=[LESSON4_STOCK_SCENE])),
                output_path=report_path,
                integrity_path=os.path.join(directory, "missing.json"))
            self.assertFalse(report["publish_ready"])
            with mock.patch.dict(os.environ, {"TEST_MODE": "1"}):
                with self.assertRaises(RuntimeError):
                    require_publish_ready(report_path, pipeline="daily")

    def test_test_mode_preview_exempts_only_missing_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            update_production_qa_report(
                _write_manifest(directory, _clean_manifest()),
                output_path=report_path,
                integrity_path=os.path.join(directory, "missing.json"))
            with mock.patch.dict(os.environ, {"TEST_MODE": "1"}):
                require_publish_ready(report_path, pipeline="daily")

    def test_not_checked_blocks_publish_without_evidence(self):
        # 非核心量測維度 not_checked 且無逐幕證據：不得裸 publish。
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            manifest = _clean_manifest()
            manifest["output_validation"]["main"][
                "production_quality_audit"] = {
                    "status": "partial",
                    "not_checked_dimensions": ["visual_motion_diversity"],
                    "dimensions": {
                        "visual_motion_diversity": {"status": "not_checked"}},
                    "findings": [],
                }
            report = update_production_qa_report(
                _write_manifest(directory, manifest),
                output_path=report_path,
                integrity_path=os.path.join(directory, "missing.json"))
            self.assertFalse(report["publish_ready"])
            codes = [f["code"] for f in report["hard_failures"]]
            self.assertIn("qa_dimensions_not_checked", codes)

    def test_core_not_checked_blocks_even_with_evidence(self):
        # 核心維度（ending_cta）not_checked：證據清單也不能替代，永遠擋。
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            manifest = _clean_manifest(
                strict_review_evidence=GOOD_EVIDENCE)
            manifest["output_validation"]["main"][
                "production_quality_audit"] = {
                    "status": "partial",
                    "not_checked_dimensions": ["ending_cta"],
                    "dimensions": {
                        "ending_cta": {"status": "not_checked"}},
                    "findings": [],
                }
            report = update_production_qa_report(
                _write_manifest(directory, manifest),
                output_path=report_path,
                integrity_path=os.path.join(directory, "missing.json"))
            self.assertFalse(report["publish_ready"])
            codes = [f["code"] for f in report["hard_failures"]]
            self.assertIn("qa_dimensions_not_checked", codes)
            with self.assertRaises(RuntimeError):
                require_publish_ready(report_path, pipeline="daily")

    def test_stale_report_claiming_publish_ready_rechecked(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "qa.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({
                    "pipeline": "daily", "technical_status": "passed",
                    "publish_ready": True,
                    "outputs": {"main": {"status": "passed"}},
                }, handle)
            with self.assertRaisesRegex(
                    RuntimeError, "strict_review_evidence_missing"):
                require_publish_ready(path, pipeline="daily")

    def test_unlisted_review_upload_exempts_missing_evidence(self):
        # 2026-12-25 日報 run 51666107192：主片渲染完成、唯一 hard
        # failure 是證據缺失，unlisted 驗收上傳被擋＝死結（證據是
        # 審查驗收片之後才產生的）。不公開放行，公開照擋。
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            update_production_qa_report(
                _write_manifest(directory, _clean_manifest()),
                output_path=report_path,
                integrity_path=os.path.join(directory, "missing.json"))
            require_publish_ready(report_path, pipeline="daily",
                                  privacy_status="unlisted")
            require_publish_ready(report_path, pipeline="daily",
                                  privacy_status="private")
            with self.assertRaises(RuntimeError):
                require_publish_ready(report_path, pipeline="daily",
                                      privacy_status="public")
            # 未指定 privacy 且環境未設＝fail-closed 當 public。
            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(RuntimeError):
                    require_publish_ready(report_path, pipeline="daily")

    def test_claim_mismatch_blocks_even_unlisted_review_upload(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path = os.path.join(directory, "qa.json")
            update_production_qa_report(
                _write_manifest(directory, _clean_manifest(
                    strict_review_evidence=GOOD_EVIDENCE,
                    scene_claims=[LESSON4_STOCK_SCENE])),
                output_path=report_path,
                integrity_path=os.path.join(directory, "missing.json"))
            with self.assertRaises(RuntimeError):
                require_publish_ready(report_path, pipeline="daily",
                                      privacy_status="unlisted")



if __name__ == "__main__":
    unittest.main()
