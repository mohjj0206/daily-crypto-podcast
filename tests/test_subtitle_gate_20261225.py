"""字幕完整呈現閘門回歸測試（Mo 2026-12-25 14:21-14:24 明令）。

教訓形狀：比特汪 EP01 火焰字全幕、字幕被擠掉，公開後被 Mo 抓。
本測試鎖死：無字幕擋、火焰字全幕擋、字幕被 logo 擋擋、保留區
外／字級過小／多行擋、抽幀證據缺失或未填擋、正常通過，以及
strict_review／bundle 公開複核接線（未傳字幕證據公開
fail-closed、不公開驗收放行）。
"""
import unittest

from media.strict_review_gate import (
    bundle_block_reasons, enforce_strict_review_gate,
    strict_review_reasons)
from media.subtitle_gate import subtitle_gate_reasons


def _scene(index, **overrides):
    scene = {
        "scene": index,
        "start_seconds": (index - 1) * 10,
        "end_seconds": index * 10,
        "narration_text": f"第{index}幕旁白說明市場變化與風險",
        "subtitle_text": f"第{index}幕旁白說明市場變化與風險",
        "emphasis": False,
        "subtitle_bbox": [0.2, 0.85, 0.8, 0.93],
        "font_size_px": 48,
        "line_count": 1,
        "occluders": {"logo": [0.92, 0.02, 0.98, 0.08],
                      "credit": [0.02, 0.02, 0.3, 0.06]},
    }
    scene.update(overrides)
    return scene


def _evidence(**overrides):
    evidence = {
        "duration_seconds": 100,
        "frame_width": 1920,
        "frame_height": 1080,
        "scenes": [_scene(i) for i in range(1, 11)],
        "frame_checks": [{
            "time_seconds": t,
            "frame": f"frames/t{t:04d}.jpg",
            "subtitle_visible": True,
            "subtitle_readable": True,
            "subtitle_occluded": False,
        } for t in range(5, 100, 10)],
    }
    evidence.update(overrides)
    return evidence


class SubtitleGateTests(unittest.TestCase):
    def test_normal_evidence_passes(self):
        self.assertEqual(subtitle_gate_reasons(_evidence()), [])

    def test_missing_evidence_fail_closed(self):
        self.assertIn("subtitle_evidence_missing",
                      subtitle_gate_reasons(None)[0])
        self.assertTrue(subtitle_gate_reasons({}))
        self.assertTrue(subtitle_gate_reasons("/nope/subtitle.json"))

    def test_scene_without_subtitle_blocked(self):
        evidence = _evidence()
        evidence["scenes"][3]["subtitle_text"] = ""
        reasons = subtitle_gate_reasons(evidence)
        self.assertTrue(any(r.startswith("subtitle_missing")
                            for r in reasons), reasons)

    def test_subtitle_narration_mismatch_blocked(self):
        evidence = _evidence()
        evidence["scenes"][0]["subtitle_text"] = "完全無關的舊字幕殘留在這裡"
        reasons = subtitle_gate_reasons(evidence)
        self.assertTrue(any("subtitle_narration_mismatch" in r
                            for r in reasons), reasons)

    def test_flame_text_full_video_blocked(self):
        # EP01 教訓形狀：火焰字全幕取代字幕。
        evidence = _evidence(scenes=[
            _scene(i, emphasis=True, subtitle_text="",
                   emphasis_text=f"火焰大字{i}")
            for i in range(1, 11)])
        reasons = subtitle_gate_reasons(evidence)
        self.assertTrue(any("subtitle_emphasis_overuse" in r
                            for r in reasons), reasons)

    def test_one_key_emphasis_scene_passes(self):
        evidence = _evidence()
        evidence["scenes"][0].update(
            emphasis=True, subtitle_text="", emphasis_text="關鍵一句")
        self.assertEqual(subtitle_gate_reasons(evidence), [])

    def test_subtitle_occluded_by_logo_blocked(self):
        evidence = _evidence()
        evidence["scenes"][0]["occluders"] = {
            "logo": [0.75, 0.84, 0.85, 0.95]}
        reasons = subtitle_gate_reasons(evidence)
        self.assertTrue(any(r.startswith("subtitle_occluded")
                            and "logo" in r for r in reasons), reasons)

    def test_outside_reserved_zone_blocked(self):
        evidence = _evidence()
        evidence["scenes"][0]["subtitle_bbox"] = [0.2, 0.4, 0.8, 0.48]
        reasons = subtitle_gate_reasons(evidence)
        self.assertTrue(any("subtitle_outside_reserved_zone" in r
                            for r in reasons), reasons)

    def test_font_too_small_and_too_many_lines_blocked(self):
        evidence = _evidence()
        evidence["scenes"][0]["font_size_px"] = 16
        evidence["scenes"][1]["line_count"] = 3
        reasons = subtitle_gate_reasons(evidence)
        self.assertTrue(any("subtitle_font_too_small" in r
                            for r in reasons), reasons)
        self.assertTrue(any("subtitle_too_many_lines" in r
                            for r in reasons), reasons)

    def test_missing_geometry_blocked(self):
        evidence = _evidence()
        del evidence["scenes"][0]["subtitle_bbox"]
        reasons = subtitle_gate_reasons(evidence)
        self.assertTrue(any("subtitle_geometry_missing" in r
                            for r in reasons), reasons)

    def test_frame_check_missing_blocked(self):
        reasons = subtitle_gate_reasons(_evidence(frame_checks=[]))
        self.assertTrue(any("subtitle_frame_check_missing" in r
                            for r in reasons), reasons)

    def test_frame_check_unfilled_blocked(self):
        # frame_check_10s 骨架未逐張填寫（null）不得通過。
        evidence = _evidence()
        evidence["frame_checks"][0]["subtitle_visible"] = None
        reasons = subtitle_gate_reasons(evidence)
        self.assertTrue(any("subtitle_frame_check_incomplete" in r
                            for r in reasons), reasons)

    def test_frame_check_failed_and_gap_blocked(self):
        evidence = _evidence()
        evidence["frame_checks"][2]["subtitle_occluded"] = True
        del evidence["frame_checks"][5:8]
        reasons = subtitle_gate_reasons(evidence)
        self.assertTrue(any("subtitle_frame_check_failed" in r
                            for r in reasons), reasons)
        self.assertTrue(any("subtitle_frame_check_coverage_gap" in r
                            for r in reasons), reasons)


class StrictReviewWiringTests(unittest.TestCase):
    def _strict_evidence(self, subtitle_evidence):
        return {
            "review_method": "full_watch_listen",
            "watched_entire_video": True,
            "listened_entire_video": True,
            "scenes": [{
                "scene": 1, "time": "00:00-01:40",
                "claim": "旁白宣稱", "actual_visual": "畫面實際",
                "screenshot_evidence": "evidence/scene01.png",
                "passed": True,
            }],
            "subtitle_evidence": subtitle_evidence,
        }

    def test_strict_review_reasons_include_subtitle_defects(self):
        bad = _evidence()
        bad["scenes"][0]["subtitle_text"] = ""
        reasons = strict_review_reasons(
            scenes=[], evidence=self._strict_evidence(bad))
        self.assertTrue(any(r.startswith("subtitle_missing")
                            for r in reasons), reasons)

    def test_subtitle_defect_blocks_even_unlisted(self):
        bad = _evidence(scenes=[
            _scene(i, emphasis=True, subtitle_text="",
                   emphasis_text="火焰") for i in range(1, 11)])
        with self.assertRaises(RuntimeError):
            enforce_strict_review_gate(
                [], self._strict_evidence(bad),
                pipeline="bitdog", privacy="unlisted")

    def test_bundle_public_without_subtitle_evidence_fail_closed(self):
        bundle = {"strict_review_evidence": {
            "review_method": "full_watch_listen",
            "watched_entire_video": True,
            "listened_entire_video": True,
            "scenes": [{
                "scene": 1, "time": "00:00-00:12", "claim": "宣稱",
                "actual_visual": "畫面",
                "screenshot_evidence": "evidence/scene01.png",
                "passed": True,
            }],
        }}
        reasons = bundle_block_reasons(bundle, "public")
        self.assertTrue(any("subtitle_evidence_missing" in r
                            for r in reasons), reasons)
        # 不公開驗收版放行，先看片補證據。
        self.assertEqual(bundle_block_reasons(bundle, "unlisted"), [])
        # 補上合格字幕證據後公開通過。
        bundle["subtitle_evidence"] = _evidence()
        self.assertEqual(bundle_block_reasons(bundle, "public"), [])

    def test_bundle_recorded_subtitle_reasons_block_public(self):
        bundle = {
            "strict_review_evidence": self._strict_evidence(_evidence()),
            "subtitle_gate_reasons": ["subtitle_missing:scene1:無字幕"],
        }
        reasons = bundle_block_reasons(bundle, "public")
        self.assertTrue(any("subtitle_missing" in r for r in reasons),
                        reasons)

    def test_generic_scenes_without_subtitle_fields_not_flagged(self):
        # 素材清單形狀（無字幕欄位）不誤判無字幕；缺證據由
        # bundle 公開複核擋，不在逐幕宣稱核對誤殺。
        scenes = [{"anchor_text": "講解步驟。", "media_source": "library"}]
        reasons = strict_review_reasons(
            scenes=scenes,
            evidence=self._strict_evidence(_evidence()))
        self.assertEqual(
            [r for r in reasons if r.startswith("subtitle_")], [])


if __name__ == "__main__":
    unittest.main()
