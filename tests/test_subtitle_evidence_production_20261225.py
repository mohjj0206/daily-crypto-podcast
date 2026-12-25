"""字幕證據生產端測試（Mo 2026-12-25）。

閘門已合併但生產端未產 subtitle_evidence 會公開 fail-closed；
本測試鎖死共用產出（ASS 解析／逐幕組裝／骨架不代填）與各線
呼叫端接線（日報/喵懂/新手 bundle、好書 QA、Shorts builders、
比特汪、名人訪談 upload/scaffold）。
"""
import json
import os
import tempfile
import unittest

from media.subtitle_evidence import (
    build_subtitle_evidence, enforce_subtitle_gate,
    evidence_from_ass, parse_ass_subtitles, produce_for_bundle,
    write_subtitle_evidence)
from media.subtitle_gate import subtitle_gate_reasons

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _filled_checks(duration):
    return [{
        "time_seconds": t, "frame": f"frames/t{t:04d}.jpg",
        "subtitle_visible": True, "subtitle_readable": True,
        "subtitle_occluded": False,
    } for t in range(5, int(duration), 10)]


ASS = """[Script Info]
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans CJK TC,66,&H00FFFFFF,2,360,360,60,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:09.00,Default,,0,0,0,,比特幣今天衝到四萬九
Dialogue: 0,0:00:09.00,0:00:19.00,Default,,0,0,0,,{\\an2}空單被清算，風險還在
Dialogue: 0,0:00:19.00,0:00:29.00,Default,,0,0,0,,恐懼指數只有十三
"""


class ProductionEvidenceTests(unittest.TestCase):
    def test_ass_parse_and_evidence_passes_when_checks_filled(self):
        with tempfile.TemporaryDirectory() as tmp:
            ass = os.path.join(tmp, "subs.ass")
            open(ass, "w", encoding="utf-8").write(ASS)
            scenes, play_x, play_y = parse_ass_subtitles(ass)
            self.assertEqual((play_x, play_y), (1920, 1080))
            self.assertEqual(len(scenes), 3)
            self.assertEqual(scenes[0]["font_size_px"], 66)
            evidence = evidence_from_ass(
                ass, layout_preset="broadcast_ass", pipeline="daily",
                frame_checks=_filled_checks(29))
            self.assertEqual(subtitle_gate_reasons(evidence), [])

    def test_skeleton_checks_not_autofilled(self):
        evidence = build_subtitle_evidence(
            [{"narration": "旁白一句", "subtitle": "旁白一句",
              "duration_seconds": 20}],
            layout_preset="bitdog_720p", pipeline="bitdog")
        self.assertTrue(all(
            c["subtitle_visible"] is None
            for c in evidence["frame_checks"]))
        self.assertTrue(subtitle_gate_reasons(evidence))

    def test_produce_for_bundle_missing_ass_fail_closed(self):
        path, reasons = produce_for_bundle("/nope/subs.ass")
        self.assertIsNone(path)
        self.assertTrue(reasons[0].startswith(
            "subtitle_evidence_missing"))

    def test_write_and_enforce_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "subtitle_evidence.json")
            scenes = [{
                "scene": i, "start_seconds": (i - 1) * 10,
                "end_seconds": i * 10,
                "narration_text": f"第{i}幕旁白說明市場",
                "subtitle_text": f"第{i}幕旁白說明市場",
            } for i in range(1, 4)]
            _ev, reasons = write_subtitle_evidence(
                out, scenes, duration_seconds=30,
                layout_preset="shorts_grok_1080x1920",
                pipeline="shorts",
                frame_checks=_filled_checks(30))
            self.assertEqual(reasons, [])
            self.assertEqual(
                enforce_subtitle_gate(out, "public", "shorts"), [])
            with self.assertRaises(RuntimeError):
                enforce_subtitle_gate(
                    os.path.join(tmp, "missing.json"), "public")
            # 不公開警告放行
            self.assertTrue(enforce_subtitle_gate(
                os.path.join(tmp, "missing.json"), "unlisted"))

    def test_bitdog_window_evidence_shape(self):
        scenes = []
        for i in range(10):
            scenes.append({
                "scene": i + 1, "start_seconds": i * 10,
                "end_seconds": i * 10 + 10,
                "narration_text": "比特汪旁白說明這一幕",
                "subtitle_text": "比特汪旁白說明這一幕",
                "emphasis": i == 0,
                "emphasis_text": "火焰大字" if i == 0 else "",
                "subtitle_bbox": [200, 626, 1080, 680],
                "occluders": {"logo": [1198, 638, 1266, 706],
                              "credit": [8, 6, 300, 34]},
            })
        evidence = build_subtitle_evidence(
            scenes, duration_seconds=100,
            layout_preset="bitdog_720p", pipeline="bitdog",
            frame_checks=_filled_checks(100))
        self.assertEqual(subtitle_gate_reasons(evidence), [])

    def test_producers_wired(self):
        checks = {
            "build_and_upload.py": "produce_for_bundle",
            "build_minimal_story.py": "produce_for_bundle",
            "build_special_topic.py": "produce_for_bundle",
            "scripts/book_deep_dive.py": "subtitle_evidence",
            "video_engine_v2/build_shorts_grok.py":
                "write_subtitle_evidence",
            "video_engine_v2/shorts_builder.py":
                "write_subtitle_evidence",
            "scripts/bitdog_pipeline.py": "subtitle_evidence.json",
            "scripts/bitdog_upload.py": "subtitle_gate_reasons",
            "episodes/erchuang-caitlin-long-20261225/upload.py":
                "enforce_subtitle_gate",
            "episodes/erchuang-anthropic-20261224/upload.py":
                "enforce_subtitle_gate",
            "scripts/erchuang_scaffold.py": "subtitle_evidence.json",
        }
        for rel, needle in checks.items():
            with open(os.path.join(ROOT, rel),
                      encoding="utf-8") as handle:
                self.assertIn(needle, handle.read(), rel)


if __name__ == "__main__":
    unittest.main()
