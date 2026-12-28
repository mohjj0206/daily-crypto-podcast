"""2026-12-28 早上審計：好書/單人線笑話閘門生產接線回歸測試。

背景：check_joke_flavor 原本只有日報 script_writer 呼叫，好書每章
2–3 處鬥嘴、單人線 >=2 笑話梗（Mo 2026-12-26）無生產閘門。
本次：narration_rules.check_book_chapter_jokes 逐章結構計數、
book_deep_dive report/QA reasons＋公開 fail-closed、bitdog_pipeline
正式集 validate 笑話梗閘門（標記計數後剝除，不進字幕/TTS）。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from scripts.narration_rules import (  # noqa: E402
    check_book_chapter_jokes, joke_flavor_reasons)

BANTER_CHAPTER = [
    {"role": "男", "text": "這本書厚到可以墊桌腳。"},
    {"role": "女", "text": "桌腳表示壓力很大。[[鬥嘴]]"},
    {"role": "女", "text": "作者又挖了一個坑。"},
    {"role": "男", "text": "讀者已經自己帶鏟子了。[[鬥嘴]]"},
]


class BookChapterJokeTests(unittest.TestCase):
    def test_two_banter_exchanges_pass(self):
        result = check_book_chapter_jokes([("第一幕：開場", BANTER_CHAPTER)])
        self.assertTrue(result["ok"])
        self.assertEqual(result["chapters"][0]["banter"], 2)
        self.assertEqual(result["reasons"], [])

    def test_missing_banter_reports_per_chapter(self):
        result = check_book_chapter_jokes([
            ("第一幕：開場", BANTER_CHAPTER),
            ("第二幕：正文", [{"role": "男", "text": "全程正經講解。"}]),
        ])
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["reasons"]), 1)
        self.assertIn("第二幕", result["reasons"][0])

    def test_solo_metaphor_marker_not_counted(self):
        result = check_book_chapter_jokes([("第一幕", [
            {"role": "男", "text": "餐廳還開著，熟客先退會員卡。[[鬥嘴]]"},
            {"role": "男", "text": "守不住，但也沒摔下去。[[鬥嘴]]"},
        ])])
        self.assertFalse(result["ok"])
        self.assertEqual(result["chapters"][0]["banter"], 0)
        self.assertEqual(result["chapters"][0]["invalid_banter_markers"], 2)

    def test_solo_reasons_helper(self):
        self.assertEqual(
            joke_flavor_reasons("梗一[[笑話梗]]梗二[[笑話梗]]", line="solo"), [])
        self.assertTrue(joke_flavor_reasons("只有正經內容", line="solo"))


class ProductionWiringTests(unittest.TestCase):
    def test_book_pipeline_wires_joke_gate(self):
        source = (ROOT / "scripts" / "book_deep_dive.py").read_text(
            encoding="utf-8")
        self.assertIn("check_book_chapter_jokes", source)
        self.assertIn('"joke_flavor_reasons"', source)
        self.assertIn("[JokeFlavor] QA 無笑話梗閘門紀錄，擋公開", source)
        self.assertIn("strip_joke_markers(_entry[\"text\"])", source)

    def test_bitdog_formal_joke_gate_and_marker_strip(self):
        import bitdog_pipeline as bp
        scenes = [{
            "type": "host_full", "host": "excited",
            "chunks": [{"subtitle": "開場短句",
                        "narration": "錢包瘦了，膽子先胖了[[笑話梗]]"}],
        }, {
            "type": "material_full",
            "material": {"url": "https://example.org/a.webm", "id": "a",
                         "credit": "Credit: Example"},
            "chunks": [{"subtitle": "結尾短句",
                        "narration": "市場沒睡，帳單先醒了[[笑話梗]]"}],
        }]
        ep = {"episode_id": "t", "title": "測試標題？", "formal": False,
              "tts": {"provider": "piper"}, "scenes": scenes}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "episode.json"
            path.write_text(json.dumps(ep, ensure_ascii=False),
                            encoding="utf-8")
            loaded = bp.load_episode(path)
        self.assertEqual(sum(s["joke_gags"] for s in loaded["scenes"]), 2)
        for scene in loaded["scenes"]:
            for chunk in scene["chunks"]:
                self.assertNotIn("[[", chunk["narration"])
                self.assertNotIn("笑話梗", chunk["narration"])
        errors, warnings, stats = bp.validate(loaded, check_files=False)
        self.assertEqual(stats["joke_gags"], 2)
        self.assertFalse(any("笑話梗" in w for w in warnings))

    def test_bitdog_formal_missing_gags_blocked(self):
        import bitdog_pipeline as bp
        source = (ROOT / "scripts" / "bitdog_pipeline.py").read_text(
            encoding="utf-8")
        self.assertIn("SOLO_JOKE_GAGS_MIN = 2", source)
        self.assertIn("單人線正式集須", source)
        self.assertEqual(bp.SOLO_JOKE_GAGS_MIN, 2)


if __name__ == "__main__":
    unittest.main()
