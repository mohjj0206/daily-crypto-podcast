import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "tts_voice_audition.py"
SPEC = importlib.util.spec_from_file_location("tts_voice_audition", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class TTSVoiceAuditionTests(unittest.TestCase):
    def test_profiles_cover_google_and_two_azure_pairs(self):
        self.assertEqual(
            set(MODULE.PROFILES),
            {"google_wavenet_baseline", "azure_yunjhe_hsiaochen", "azure_yunjhe_hsiaoyu"},
        )

    def test_samples_are_traditional_chinese_and_cover_finance_terms(self):
        joined = " ".join(MODULE.SAMPLES.values())
        for term in ("比特幣", "RSI", "MVRV Z-Score", "ETF"):
            self.assertIn(term, joined)

    def test_azure_voice_ids_are_expected(self):
        self.assertEqual(MODULE.PROFILES["azure_yunjhe_hsiaochen"]["male"][1], "zh-TW-YunJheNeural")
        self.assertEqual(MODULE.PROFILES["azure_yunjhe_hsiaochen"]["female"][1], "zh-TW-HsiaoChenNeural")
        self.assertEqual(MODULE.PROFILES["azure_yunjhe_hsiaoyu"]["female"][1], "zh-TW-HsiaoYuNeural")


if __name__ == "__main__":
    unittest.main()
