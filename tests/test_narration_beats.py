"""口播重點擷取與時間對齊的單元測試（純函式，不呼叫任何外部服務）。"""
import unittest

from scripts.narration_beats import (
    align_points_to_narration,
    clean_spoken,
    derive_key_points,
    extract_narration_beats,
    key_phrase,
    normalize_segments,
    score_sentence,
    split_sentences,
)


NARRATION = [
    ("[excited] 歡迎回到幣看深潛，本汪今天要帶大家看比特幣的供給機制。", 8.0),
    ("比特幣供給上限是協議規則，市場普遍把它視為稀缺性的核心。", 12.0),
    ("可是稀缺只是價值形成的其中一個條件，不是價值保證。那麼需求從哪裡來呢？", 14.0),
    ("第四幕的結論是：數位黃金是一個有解釋力的定位，但它不是保本承諾。", 13.0),
]


class NarrationBeatsTests(unittest.TestCase):
    def test_segments_are_normalized_with_cumulative_start_times(self):
        rows = normalize_segments([("第一句。", 2.0), ("", 3.0), {"text": "第三句。", "duration": 4}, ("壞資料", "x")])
        self.assertEqual([row["text"] for row in rows], ["第一句。", "第三句。"])
        self.assertEqual([row["start"] for row in rows], [0.0, 5.0])
        self.assertEqual(clean_spoken("[happy]  你好   世界 "), "你好 世界")

    def test_sentences_keep_their_offsets_and_closing_quotes(self):
        rows = split_sentences("他說：「不是保本。」然後離開。")
        self.assertEqual([text for text, _ in rows], ["他說：「不是保本。」", "然後離開。"])
        self.assertEqual(rows[1][1], len("他說：「不是保本。」"))

    def test_key_phrase_is_a_verbatim_excerpt_within_the_character_budget(self):
        sentence = "第四幕的結論是：數位黃金是一個有解釋力的定位，但它不是保本承諾。"
        phrase = key_phrase(sentence, 24)
        self.assertLessEqual(len(phrase), 24)
        self.assertIn(phrase, sentence)
        # 「……的結論是：」是引言，真正的重點是冒號之後的內容。
        self.assertTrue(phrase.startswith("數位黃金"))

    def test_key_phrase_never_shows_half_of_a_quotation(self):
        phrase = key_phrase("談「數位黃金」這個比喻之前，要先知道黃金為什麼被當成價值儲存工具。", 14)
        self.assertEqual(phrase.count("「"), phrase.count("」"))
        short = key_phrase("看到網路圖表說「美元九成購買力消失」。", 30)
        self.assertTrue(short.endswith("」"))

    def test_leading_connectives_are_removed_without_changing_meaning(self):
        self.assertEqual(key_phrase("可是黃金不會因為忘記密碼就突然無法拿出來。", 30), "黃金不會因為忘記密碼就突然無法拿出來")
        # 「而不是」不能被削成「不是」：那會把對比句變成獨立的否定句。
        self.assertTrue(key_phrase("而不是傳統企業的本益比。", 30).startswith("而不是"))

    def test_banter_and_questions_score_below_content_sentences(self):
        content = score_sentence("比特幣供給上限是協議規則，市場普遍把它視為稀缺性的核心。")
        self.assertGreater(content, score_sentence("歡迎回到幣看深潛，本汪今天要帶大家看比特幣。"))
        self.assertGreater(content, score_sentence("那麼需求到底是從哪裡來的呢？"))

    def test_beats_are_extractive_ordered_and_skip_greetings(self):
        beats = extract_narration_beats(NARRATION, title="數位黃金與資產定位", max_chars=26)
        self.assertGreaterEqual(len(beats), 2)
        full_text = "".join(text for text, _ in NARRATION)
        for beat in beats:
            self.assertIn(beat["text"].rstrip("…"), full_text)
            self.assertLessEqual(len(beat["text"]), 26)
        self.assertEqual([beat["start"] for beat in beats], sorted(beat["start"] for beat in beats))
        self.assertFalse(any("歡迎回到" in beat["text"] or "本汪" in beat["text"] for beat in beats))
        self.assertFalse(any(beat["text"].endswith("呢") for beat in beats))
        # 重點出現的時間落在它所屬口播句子的時間範圍內。
        self.assertGreaterEqual(beats[0]["start"], 8.0)

    def test_beats_keep_a_minimum_reading_gap(self):
        dense = [("比特幣不是保本承諾。風險代表必須控制部位。成本取決於保管方式。", 6.0)] * 4
        beats = extract_narration_beats(dense, min_gap=7.0)
        for previous, current in zip(beats, beats[1:]):
            self.assertGreaterEqual(current["start"] - previous["start"], 7.0)

    def test_points_are_aligned_to_the_sentence_that_mentions_them(self):
        points = ["供給上限是協議規則", "稀缺不是價值保證", "數位黃金不是保本承諾"]
        result = align_points_to_narration(points, NARRATION, 47.0)
        self.assertEqual(result["matched"], [True, True, True])
        times = result["times"]
        self.assertEqual(times, sorted(times))
        self.assertTrue(8.0 <= times[0] < 20.0)
        self.assertTrue(20.0 <= times[1] < 34.0)
        self.assertTrue(34.0 <= times[2] < 47.0)

    def test_unmatched_points_are_interpolated_and_stay_inside_the_scene(self):
        result = align_points_to_narration(
            ["供給上限是協議規則", "完全無關的火星殖民計畫", "數位黃金不是保本承諾"], NARRATION, 47.0,
        )
        self.assertEqual(result["matched"], [True, False, True])
        times = result["times"]
        self.assertTrue(times[0] < times[1] < times[2] <= 47.0)
        empty = align_points_to_narration(["甲", "乙"], [], 10.0)
        self.assertEqual(empty["matched"], [False, False])
        self.assertTrue(0 <= empty["times"][0] < empty["times"][1] <= 10.0)

    def test_chapter_key_points_follow_spoken_order_and_stand_alone(self):
        texts = [text for text, _ in NARRATION]
        points = derive_key_points(texts, title="數位黃金與資產定位", count=3, max_chars=28)
        self.assertGreaterEqual(len(points), 2)
        joined = "".join(texts)
        positions = [joined.index(point.rstrip("…")) for point in points]
        self.assertEqual(positions, sorted(positions))
        for point in points:
            self.assertLessEqual(len(point), 28)
            self.assertFalse(point.startswith(("而", "但", "所以", "因為")))
        self.assertEqual(derive_key_points([], title="空白"), [])


class NarrationBeatsPipelineContractTests(unittest.TestCase):
    def test_mini_story_forwards_per_sentence_tts_timing_to_the_slide_renderer(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        story = (root / "build_minimal_story.py").read_text(encoding="utf-8")
        # 逐句口播與實際 TTS 秒數必須跟著 page 進到 Revideo，文字疊層才能對齊講述內容。
        self.assertIn('page["_narration_segments"] = _normalize_narration_segments(reveal_segments)', story)
        renderer = (root / "media" / "revideo_renderer.py").read_text(encoding="utf-8")
        self.assertIn('narration_segments=scene.get("_narration_segments")', renderer)
        book = (root / "scripts" / "book_deep_dive.py").read_text(encoding="utf-8")
        self.assertIn("derive_key_points(", book)

    def test_narration_segments_are_json_serializable_for_scene_cache_keys(self):
        import json

        rows = normalize_segments(NARRATION)
        self.assertEqual(json.loads(json.dumps(rows, ensure_ascii=False)), rows)
        self.assertEqual(rows[1]["start"], 8.0)
        self.assertTrue(all(set(row) == {"text", "start", "duration"} for row in rows))


if __name__ == "__main__":
    unittest.main()
