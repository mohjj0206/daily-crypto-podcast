"""2026-12-28 下午寫死版型審計回歸測試。

1. 週報 episode JSON 24 shots 兩種 scene 交替 + sfx 全 whoosh
   （cache_to_episode_v2.py 不在 repo，手寫產物無閘門）→
   shot_diversity_gate 必須擋；依內容多 scene + 稀疏 sfx 通過。
2. Shorts mIZ0hSNpXTg 字幕重點句濃縮（覆蓋 0.21-0.47）+
   frame_checks 全 null 卻公開 → subtitle_gate 逐字覆蓋檢查
   必須抓；逐字含阿拉伯數字改寫必須通過。
3. set_youtube_privacy 翻公開繞過字幕閘門 → 接線檢查。
"""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shot_gate = _load("shot_diversity_gate",
                  "video_engine_v2/shot_diversity_gate.py")
subtitle_gate = _load("subtitle_gate", "media/subtitle_gate.py")


class ShotDiversityGateTest(unittest.TestCase):
    def test_today_weekly_shape_blocked(self):
        shots = [{"id": f"s{i:02d}",
                  "scene": "v2_studio_banter" if i % 2 else "v2_headline_zoom",
                  "sfx": "whoosh"} for i in range(24)]
        reasons = shot_gate.shot_plan_reasons(shots)
        joined = " ".join(reasons)
        self.assertIn("shot_scene_diversity", joined)
        self.assertIn("shot_sfx_dominance", joined)
        self.assertIn("shot_sfx_coverage", joined)
        self.assertIn("shot_sfx_adjacent_repeat", joined)

    def test_dynamic_plan_passes(self):
        scenes = ["v2_studio_banter", "v2_headline_zoom", "v2_surge_chart",
                  "v2_fear_gauge", "v2_timeline", "v2_compare"]
        sfx = ["impact", "", "", "chime", "", "whoosh"]
        shots = [{"id": f"s{i:02d}", "scene": scenes[i % len(scenes)],
                  "sfx": sfx[i % len(sfx)]} for i in range(24)]
        self.assertEqual(shot_gate.shot_plan_reasons(shots), [])

    def test_small_sample_not_checked(self):
        shots = [{"scene": "v2_studio_banter", "sfx": "whoosh"}] * 4
        self.assertEqual(shot_gate.shot_plan_reasons(shots), [])


# 今日 Shorts mIZ0hSNpXTg 真實 s1-s8 形狀（旁白 vs 燒入字幕）
TODAY_PAIRS = [
    ("比特幣挖礦難度一天降百分之五點九四！二零二六年，變成十七年來第一個難度全年下降的年份。",
     "挖礦難度一天降5.94%17年來首度全年下降"),
    ("年初難度還有一百四十八點二六兆，年末只剩一百二十六點六七兆，全年低了約百分之十四點六。",
     "年初難度一百四十八點二六兆年末只剩一百二十六點六七兆"),
    ("今年二十六次調整，有十四次向下，打破二零二零年十一次的紀錄；下一次調整約明年一月十日，今年已經鎖定。",
     "今年二十六次調整十四次向下下一次調整約明年一月十日"),
    ("背後是算力退場：過去七天全網算力平均約八百五十九 EH 每秒，比去年同期少了約兩成。",
     "全網算力約859 EH/s比去年同期少約兩成"),
    ("連二零二一年中國挖礦禁令、單次降約兩成八，全年最後還是上升；這次礦機像貓聽到洗澡，先跑一波。",
     "2021年中國禁令也沒做到礦機像貓聽到洗澡先跑"),
    ("但先別嚇自己：難度下降是協議自動調節，讓出塊回到約十分鐘，不等於比特幣突然不安全。",
     "難度下降是自動調節不等於比特幣不安全"),
    ("它證明礦工今年很辛苦，不證明價格下一步往哪走。我們還是現貨分批、不開槓桿，難度表不是明牌。",
     "難度降不是買賣訊號我們現貨分批不槓桿"),
    ("你覺得礦工退場是警訊，還是便宜撿幣的機會？留言點題，每天兩則時事拆解，訂閱跟上，晚上見！",
     "礦工退場是警訊還是機會？留言點題，訂閱跟上"),
]

VERBATIM_PAIRS = [
    ("比特幣挖礦難度一天降百分之五點九四！二零二六年，變成十七年來第一個難度全年下降的年份。",
     "比特幣挖礦難度一天降5.94%！2026年，變成17年來第一個難度全年下降的年份。"),
    ("年初難度還有一百四十八點二六兆，年末只剩一百二十六點六七兆，全年低了約百分之十四點六。",
     "年初難度還有148.26兆，年末只剩126.67兆，全年低了約14.6%。"),
]


class VerbatimCoverageTest(unittest.TestCase):
    def test_today_keypoint_subtitles_blocked(self):
        for narration, subtitle in TODAY_PAIRS:
            coverage = subtitle_gate.verbatim_coverage(subtitle, narration)
            self.assertLess(
                coverage, subtitle_gate.MIN_VERBATIM_COVERAGE,
                f"重點句應被抓：{subtitle} coverage={coverage:.2f}")

    def test_verbatim_arabic_numerals_pass(self):
        for narration, subtitle in VERBATIM_PAIRS:
            coverage = subtitle_gate.verbatim_coverage(subtitle, narration)
            self.assertGreaterEqual(
                coverage, subtitle_gate.MIN_VERBATIM_COVERAGE,
                f"逐字數字改寫應通過：{subtitle} coverage={coverage:.2f}")

    def test_gate_reasons_flag_not_verbatim(self):
        scenes = [{
            "scene": f"s{i + 1}", "narration_text": n, "subtitle_text": s,
            "subtitle_bbox": [0.05, 0.80, 0.95, 0.95],
            "font_size_px": 48, "line_count": 1,
        } for i, (n, s) in enumerate(TODAY_PAIRS)]
        evidence = {
            "duration_seconds": 66.47, "frame_width": 1080,
            "frame_height": 1920, "scenes": scenes,
            "frame_checks": [{
                "time_seconds": t, "frame": f"frames/t{t:04d}.jpg",
                "subtitle_visible": None, "subtitle_readable": None,
                "subtitle_occluded": None,
            } for t in (5, 15, 25, 35, 45, 55, 65)],
        }
        reasons = subtitle_gate.subtitle_gate_reasons(evidence, "shorts")
        joined = " ".join(reasons)
        self.assertIn("subtitle_not_verbatim", joined)
        self.assertIn("subtitle_frame_check_incomplete", joined)


class SetPrivacyGateWiringTest(unittest.TestCase):
    def test_public_flip_requires_subtitle_evidence(self):
        source = (ROOT / "scripts" / "set_youtube_privacy.py").read_text(
            encoding="utf-8")
        self.assertIn("_subtitle_gate_check(privacy, ids)", source)
        self.assertIn("SUBTITLE_EVIDENCE_PATH", source)
        self.assertIn("subtitle_gate_reasons", source)

    def test_pipeline_wires_shot_gate_before_render(self):
        source = (ROOT / "video_engine_v2" / "pipeline.py").read_text(
            encoding="utf-8")
        self.assertIn("shot_plan_reasons(episode.get(\"shots\")", source)


if __name__ == "__main__":
    unittest.main()
