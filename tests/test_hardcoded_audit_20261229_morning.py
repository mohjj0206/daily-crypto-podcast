"""2026-12-29 早上寫死版型審計回歸測試。

build_anti_scam_episode.py 公開階段原本只查 review.json 自評
>=90 與 version 相符，就自行把主片/引流 Shorts 翻 public，
完全繞過 media/subtitle_gate（昨日 set_youtube_privacy 同形狀
繞道的第二處）。修復：scripts/anti_scam_publish_gate.py 主片/
Shorts 各自字幕證據 fail-closed，build script 翻公開前接線。

真實形狀：cathay_2026-12-28/review.json 實物只有
{"version": 8, "self_score": 90}，無任何字幕證據——此形狀
必須被擋；證據齊全且逐張填寫才通過；frame_checks 全 null
（2026-12-28 Shorts mIZ0hSNpXTg 形狀）必須被擋。
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = _load("anti_scam_publish_gate",
             "scripts/anti_scam_publish_gate.py")


def _evidence(width, height, duration=95):
    lines = [
        "收到假冒國泰航空的簡訊先別慌，先看寄件號碼是不是官方短碼。",
        "官方不會用簡訊連結叫你輸入信用卡號，這是判別真偽的第一步。",
        "自己打開官方 App 查訂位，不要點簡訊裡的任何連結。",
        "如果已經輸入資料，立刻打一六五反詐騙專線並通知銀行止付。",
    ]
    scenes = [{
        "scene": i + 1,
        "start_seconds": i * 20,
        "end_seconds": (i + 1) * 20,
        "narration_text": text,
        "subtitle_text": text,
        "subtitle_bbox": [0.05, 0.82, 0.95, 0.96],
        "font_size_px": 48,
        "line_count": 1,
    } for i, text in enumerate(lines)]
    return {
        "duration_seconds": duration,
        "frame_width": width,
        "frame_height": height,
        "scenes": scenes,
        "frame_checks": [{
            "time_seconds": t,
            "frame": f"frames/t{t:04d}.jpg",
            "subtitle_visible": True,
            "subtitle_readable": True,
            "subtitle_occluded": False,
        } for t in range(5, duration + 1, 10)],
    }


MAIN_EVIDENCE = _evidence(1920, 1080)
SHORTS_EVIDENCE = _evidence(1080, 1920, duration=45)


class AntiScamPublishGateTest(unittest.TestCase):
    def _reasons(self, review, ep_dir=None, root=None,
                 main_id="mainVid0001", shorts_id="shortsVid01"):
        return gate.anti_scam_subtitle_gate_reasons(
            review, ep_dir, root, main_id, shorts_id, environ={})

    def test_cathay_review_shape_without_evidence_blocked(self):
        # cathay_2026-12-28/review.json 真實形狀：只有 version+自評
        reasons = self._reasons({"version": 8, "self_score": 90})
        joined = " ".join(reasons)
        self.assertIn("main:subtitle_evidence_missing", joined)
        self.assertIn("shorts:subtitle_evidence_missing", joined)

    def test_valid_evidence_in_review_passes(self):
        review = {
            "version": 8, "self_score": 90,
            "subtitle_evidence_main": MAIN_EVIDENCE,
            "subtitle_evidence_shorts": SHORTS_EVIDENCE,
        }
        self.assertEqual(self._reasons(review), [])

    def test_nested_evidence_in_review_passes(self):
        review = {
            "version": 8, "self_score": 90,
            "subtitle_evidence": {
                "main": MAIN_EVIDENCE, "shorts": SHORTS_EVIDENCE},
        }
        self.assertEqual(self._reasons(review), [])

    def test_main_evidence_alone_does_not_cover_shorts(self):
        review = {"version": 8, "self_score": 90,
                  "subtitle_evidence_main": MAIN_EVIDENCE}
        reasons = self._reasons(review)
        self.assertTrue(reasons)
        self.assertTrue(all(r.startswith("shorts:") for r in reasons))

    def test_null_frame_checks_blocked(self):
        broken = json.loads(json.dumps(MAIN_EVIDENCE))
        for check in broken["frame_checks"]:
            check["subtitle_visible"] = None
            check["subtitle_readable"] = None
            check["subtitle_occluded"] = None
        review = {
            "version": 8, "self_score": 90,
            "subtitle_evidence_main": broken,
            "subtitle_evidence_shorts": SHORTS_EVIDENCE,
        }
        joined = " ".join(self._reasons(review))
        self.assertIn("main:subtitle_frame_check_incomplete", joined)

    def test_evidence_files_in_episode_dir_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            ep_dir = Path(tmp)
            (ep_dir / "subtitle_evidence_main.json").write_text(
                json.dumps(MAIN_EVIDENCE, ensure_ascii=False),
                encoding="utf-8")
            (ep_dir / "subtitle_evidence_shorts.json").write_text(
                json.dumps(SHORTS_EVIDENCE, ensure_ascii=False),
                encoding="utf-8")
            reasons = self._reasons(
                {"version": 8, "self_score": 90}, ep_dir=ep_dir)
            self.assertEqual(reasons, [])

    def test_corrupt_evidence_file_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            ep_dir = Path(tmp)
            (ep_dir / "subtitle_evidence_main.json").write_text(
                "{not json", encoding="utf-8")
            (ep_dir / "subtitle_evidence_shorts.json").write_text(
                json.dumps(SHORTS_EVIDENCE, ensure_ascii=False),
                encoding="utf-8")
            joined = " ".join(self._reasons(
                {"version": 8, "self_score": 90}, ep_dir=ep_dir))
            self.assertIn("main:subtitle_evidence_missing", joined)

    def test_missing_shorts_id_blocked(self):
        review = {
            "version": 8, "self_score": 90,
            "subtitle_evidence_main": MAIN_EVIDENCE,
            "subtitle_evidence_shorts": SHORTS_EVIDENCE,
        }
        joined = " ".join(self._reasons(review, shorts_id=None))
        self.assertIn("shorts:subtitle_evidence_missing", joined)


class AntiScamGateWiringTest(unittest.TestCase):
    def test_gate_runs_before_public_flip(self):
        source = (ROOT / "scripts"
                  / "build_anti_scam_episode.py").read_text(
                      encoding="utf-8")
        gate_at = source.index("anti_scam_subtitle_gate_reasons(")
        flip_at = source.index('v["status"]["privacyStatus"] = "public"')
        self.assertLess(gate_at, flip_at)
        self.assertIn("[Subtitle Gate] 防詐騙翻公開字幕閘門擋下", source)


if __name__ == "__main__":
    unittest.main()
