"""共用媒體純函式模組的基本回歸測試。"""

import unittest

from media.audio import _ambient_pad_samples, _chime_samples
from media.timeline import (
    calculate_slide_durations,
    compute_slide_reveal_timestamps,
    extract_dialogues_and_slide_anchors,
)


class AudioModuleTests(unittest.TestCase):
    def test_builtin_audio_samples_are_generated(self):
        ambient, ambient_rate = _ambient_pad_samples()
        chime, chime_rate = _chime_samples()
        self.assertTrue(ambient)
        self.assertTrue(chime)
        self.assertEqual(ambient_rate, 22050)
        self.assertEqual(chime_rate, 44100)


class TimelineModuleTests(unittest.TestCase):
    def test_extract_dialogues_and_slide_anchors(self):
        script = "男：[SLIDE_1] 比特幣市場觀察\n女：[SLIDE_2] 風險仍然存在"
        dialogues, anchors = extract_dialogues_and_slide_anchors(script, 2)
        self.assertEqual(len(dialogues), 2)
        self.assertNotIn("[SLIDE_1]", dialogues[0][1])
        self.assertEqual(anchors[1], 0.0)
        self.assertEqual(anchors[2], 1.0)

    def test_calculate_slide_durations(self):
        durations = calculate_slide_durations(
            {1: 0.0, 2: 10.0},
            speech_duration=20.0,
            video_intro_duration=0.0,
            slide_count=2,
            outro_pause=0.0,
        )
        self.assertEqual(durations, [10.0, 10.0])

    def test_compute_slide_reveal_timestamps(self):
        results = [(0, "a.mp3", "第一句", 2.0), (1, "b.mp3", "第二句", 2.0)]
        slides = [
            {"_body_timeline": [{"dialogue_index": 0}]},
            {"_body_timeline": [{"dialogue_index": 1}]},
        ]
        reveals = compute_slide_reveal_timestamps(
            results, {1: 0.0, 2: 1.0}, 2, visual_slides=slides
        )
        self.assertEqual(reveals[1], [0.0])
        self.assertEqual(reveals[2], [0.0])


if __name__ == "__main__":
    unittest.main()
