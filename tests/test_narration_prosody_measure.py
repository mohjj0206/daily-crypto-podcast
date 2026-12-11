"""驗證口播起伏量測工具：合成純音應量到正確基頻，且平穩純音的句內標準差要小。"""

import math
import unittest

import numpy as np

from scripts.measure_narration_prosody import estimate_f0_track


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


if __name__ == "__main__":
    unittest.main()
