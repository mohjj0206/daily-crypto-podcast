"""Book Deep Dive QA gate 回歸（run 50941457994）。

主片渲染成功 1011s 卻 Publishing blocked qa_dimensions_not_checked：
共用 Mini Story 主片 manifest extra 漏傳 ending 證據，核心維度
ending_cta 永遠 not_checked。Daily／Shorts 都已接線，唯獨 story 主片
（Book 走此引擎）漏傳。本測試以 story 形狀 manifest 實際跑 audit，
確認核心維度不再 not_checked，且 orchestrator 硬閘門不再擋。
"""
import unittest
from pathlib import Path

from media.story_qa_evidence import story_main_manifest_extra
from media.production_quality_audit import audit_production_quality, check_ending_cta
from scripts.orchestrator import _collect_hard_failures


# 嚴格審查鐵則（Mo 2026-12-22 12:28）：非核心量測維度 not_checked
# 須有整片逐幕證據清單覆蓋，否則 qa_dimensions_not_checked 硬擋。
STRICT_REVIEW_EVIDENCE = {
    "schema_version": 1, "reviewer": "test",
    "review_method": "full_watch_listen",
    "watched_entire_video": True, "listened_entire_video": True,
    "scenes": [{"scene": 1, "time": "00:00-00:10", "claim": "開場宣稱",
                "actual_visual": "畫面與宣稱一致",
                "screenshot_evidence": "evidence/scene01.png",
                "passed": True}],
}

CORE_DIMENSIONS = {
    "subtitle_timeline_integrity", "narration_timing_alignment",
    "narration_subtitle_content", "narration_slide_content",
    "ending_cta", "final_audio_asr", "visual_asset_diversity",
}


def _story_manifest():
    extra = story_main_manifest_extra(
        applied_slides=2,
        subtitle_timeline=[(10.0, 70.0, "比特幣錢包安全"),
                           (70.0, 130.0, "私鑰備份與訂閱提醒")],
        narration_segments=[
            {"segment": 1, "speaker": "女", "start_seconds": 10.0,
             "end_seconds": 70.0, "text": "比特幣錢包安全"},
            {"segment": 2, "speaker": "男", "start_seconds": 70.0,
             "end_seconds": 130.0, "text": "私鑰備份與訂閱提醒"},
        ],
        slide_layout_audit=[],
        intro_duration=10.0,
        dialogue_end=130.0,
        closing_chapter="結尾：先備份再買幣",
        outro_duration=12.0,
    )
    return {
        "pipeline": "minimal_story",
        "visual_timeline": [
            {"segment": 1, "start_seconds": 10.0, "end_seconds": 70.0,
             "duration_seconds": 60.0, "title": "開場",
             "slide_text": "開場 比特幣 錢包 安全",
             "asset_ids": ["manual-1"], "layout": "a",
             "motion": "slow_zoom_in", "transition": "fade",
             "source": "manual_visual_asset"},
            {"segment": 2, "start_seconds": 70.0, "end_seconds": 130.0,
             "duration_seconds": 60.0, "title": "結尾：先備份再買幣",
             "slide_text": "結尾 私鑰 備份 訂閱",
             "asset_ids": ["pix-2"], "layout": "b",
             "motion": "pan_left", "transition": "fade",
             "source": "Pixabay"},
        ],
        "extra": extra,
    }


class BookQaEndingEvidenceTests(unittest.TestCase):
    def test_ending_cta_passes_with_story_main_manifest_evidence(self):
        result = check_ending_cta(_story_manifest())
        self.assertEqual(result["status"], "passed", result)
        self.assertIn("訂閱", result["outro_cta"])
        self.assertGreater(result["outro_duration_seconds"], 0)

    def test_story_renderer_wires_evidence_into_main_manifest(self):
        # helper 存在不夠：render_main_story 必須真的把它傳進主片 manifest，
        # 且 Shorts 後的 manifest refresh 保留既有 extra（含 ending）。
        source = Path("build_minimal_story.py").read_text(encoding="utf-8")
        self.assertIn("extra=story_main_manifest_extra(", source)
        self.assertIn("outro_duration=OUTRO_TOTAL_DURATION", source)
        self.assertIn('story_extra = dict(story_manifest.get("extra") or {})',
                      source)

    def test_subtitle_window_starts_at_narration_not_zero(self):
        extra = _story_manifest()["extra"]
        self.assertEqual(extra["subtitle_window"]["start_seconds"], 10.0)
        self.assertEqual(extra["subtitle_window"]["end_seconds"], 130.0)

    def test_core_dimensions_checked_and_gate_not_blocked(self):
        audit = audit_production_quality(
            _story_manifest(),
            {"status": "passed", "duration_seconds": 142.0,
             "rendered_visual_qa": {"status": "ok", "warning_count": 0},
             "rendered_scene_relevance_qa": {
                 "status": "ok", "attempted": 2, "accepted": 2,
                 "rejected": 0, "unavailable": 0}},
            # ASR 由呼叫端依設計停用時為 not_applicable（非未查）；
            # 正式 Book run 啟用 ASR 實際檢查，見 workflow ASR_AUDIT_ENABLED。
            enable_asr=False,
        )
        not_checked_core = [
            d for d in audit["not_checked_dimensions"] if d in CORE_DIMENSIONS
        ]
        self.assertEqual(not_checked_core, [], audit["not_checked_dimensions"])
        self.assertEqual(
            audit["dimensions"]["ending_cta"]["status"], "passed")
        # 無逐幕證據：not_checked 維度硬擋（嚴格審查鐵則）。
        hard_no_evidence = _collect_hard_failures(
            main_output={"status": "passed"}, outputs={}, shorts=None,
            audio_qa={}, mastering_summary=None,
            quality_audits={"main": audit},
            post_render_status=audit["status"],
        )
        self.assertIn(
            "qa_dimensions_not_checked",
            [item["code"] for item in hard_no_evidence], hard_no_evidence)
        # 有整片逐幕證據且核心維度全查：閘門不擋。
        hard = _collect_hard_failures(
            main_output={"status": "passed"}, outputs={}, shorts=None,
            audio_qa={}, mastering_summary=None,
            quality_audits={"main": audit},
            post_render_status=audit["status"],
            strict_review=STRICT_REVIEW_EVIDENCE,
        )
        self.assertNotIn(
            "qa_dimensions_not_checked", [item["code"] for item in hard], hard)


if __name__ == "__main__":
    unittest.main()
