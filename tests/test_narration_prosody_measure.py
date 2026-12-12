"""驗證口播起伏量測工具：合成純音應量到正確基頻，且平穩純音的句內標準差要小。"""

import math
import unittest

import numpy as np

from scripts.measure_narration_prosody import estimate_f0_track, split_window_medians_adaptive


class ProsodyMeasureTests(unittest.TestCase):
    def test_steady_sine_reports_its_frequency_with_low_variance(self):
        rate = 16000
        duration = 3.0
        t = np.arange(int(rate * duration)) / rate
        samples = (0.5 * np.sin(2 * math.pi * 200 * t)).astype(np.float32)
        f0, rms = estimate_f0_track(samples, rate=rate)
        voiced = f0[f0 > 0]
        self.assertGreater(len(voiced), 50)
        self.assertAlmostEqual(float(np.median(voiced)), 200.0, delta=15.0)
        semitones = 12 * np.log2(voiced / float(np.median(voiced)))
        self.assertLess(float(np.std(semitones)), 1.0)

    def test_silence_reports_no_voiced_frames(self):
        samples = np.zeros(int(16000 * 1.0), dtype=np.float32)
        f0, _rms = estimate_f0_track(samples)
        self.assertEqual(int(np.sum(f0 > 0)), 0)

    def test_adaptive_split_finds_two_voice_clusters(self):
        # 固定 160Hz 分群會把中位音高落在門檻附近的男聲窗誤歸女聲群
        # （第四輪：男 137 窗／女 461 窗）。補充分群改用資料本身的雙峰。
        medians = [120.0] * 30 + [125.0] * 30 + [210.0] * 40 + [220.0] * 40
        clusters = split_window_medians_adaptive(medians)
        self.assertEqual(len(clusters), 2)
        centers = sorted(c[0] for c in clusters)
        self.assertLess(abs(centers[0] - 122.5), 5.0)
        self.assertLess(abs(centers[1] - 215.0), 5.0)
        self.assertEqual(sorted(c[1] for c in clusters), [60, 80])

    def test_adaptive_split_returns_empty_for_single_cluster(self):
        self.assertEqual(split_window_medians_adaptive([200.0] * 30), [])
        self.assertEqual(split_window_medians_adaptive([]), [])


if __name__ == "__main__":
    unittest.main()
