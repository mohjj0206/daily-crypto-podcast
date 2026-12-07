import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "tts_voice_audition.py"
SPEC = importlib.util.spec_from_file_location("tts_voice_audition", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class TTSVoiceAuditionTests(unittest.TestCase):
    def test_four_voice_comparison_variants_all_target_1_2x(self):
        self.assertEqual(set(MODULE.VARIANTS), {
            "A_taiwan_wavenet_b_a_1_2x", "B_taiwan_wavenet_c_a_1_2x",
            "C_chirp3_orus_kore_1_2x", "D_chirp3_puck_zephyr_1_2x",
        })
        for variant in MODULE.VARIANTS.values():
            if variant["mode"] == "native_rate":
                self.assertEqual(variant["rate"], 1.2)
            else:
                self.assertEqual(variant["stretch"], 1.2)

    def test_same_taiwanese_wavenet_pair(self):
        self.assertEqual(MODULE.VOICES["male"], ("cmn-TW", "cmn-TW-Wavenet-B"))
        self.assertEqual(MODULE.VOICES["female"], ("cmn-TW", "cmn-TW-Wavenet-A"))

    def test_chirp3_voice_profiles_are_explicitly_mandarin_china(self):
        orus = MODULE.VOICE_PROFILES["chirp3_orus_kore"]
        puck = MODULE.VOICE_PROFILES["chirp3_puck_zephyr"]
        self.assertEqual(orus["male"], ("cmn-CN", "cmn-CN-Chirp3-HD-Orus"))
        self.assertEqual(orus["female"], ("cmn-CN", "cmn-CN-Chirp3-HD-Kore"))
        self.assertEqual(puck["male"], ("cmn-CN", "cmn-CN-Chirp3-HD-Puck"))
        self.assertEqual(puck["female"], ("cmn-CN", "cmn-CN-Chirp3-HD-Zephyr"))
        self.assertFalse(orus["supports_speaking_rate"])
        self.assertIn("中國普通話", orus["accent_note"])

    def test_taiwanese_alternate_male_voice(self):
        profile = MODULE.VOICE_PROFILES["taiwan_wavenet_alt"]
        self.assertEqual(profile["male"], ("cmn-TW", "cmn-TW-Wavenet-C"))
        self.assertEqual(profile["female"], ("cmn-TW", "cmn-TW-Wavenet-A"))

    def test_speed_factors_isolated(self):
        self.assertEqual(MODULE.VARIANTS["A_google_native_1_2x"]["rate"], 1.2)
        self.assertEqual(MODULE.VARIANTS["B_google_native_1_0x"]["rate"], 1.0)
        self.assertEqual(MODULE.VARIANTS["C_google_pitch_preserved_1_2x"]["rate"], 1.0)
        self.assertEqual(MODULE.VARIANTS["C_google_pitch_preserved_1_2x"]["stretch"], 1.2)
        self.assertEqual(MODULE.VARIANTS["D_google_semantic_pauses"]["rate"], 1.0)

    def test_chirp3_uses_post_synthesis_1_2_speed(self):
        for name in ("E_chirp3_orus_kore_1_2x", "F_chirp3_puck_zephyr_1_2x"):
            variant = MODULE.VARIANTS[name]
            self.assertEqual(variant["rate"], 1.0)
            self.assertEqual(variant["stretch"], 1.2)
            self.assertEqual(variant["mode"], "pitch_preserved")

    def test_semantic_ssml_adds_pauses_without_rewriting_words(self):
        source = "比特幣上漲，市場很熱。真的嗎？"
        ssml = MODULE._semantic_ssml(source)
        self.assertIn("比特幣上漲，", ssml)
        self.assertIn('<break time="180ms"/>', ssml)
        self.assertIn('<break time="340ms"/>', ssml)
        self.assertIn('<break time="400ms"/>', ssml)

    def test_script_has_both_hosts_and_market_terms(self):
        joined = " ".join(MODULE.SAMPLES.values())
        for term in ("比特幣", "RSI", "MVRV Z-Score", "ETF", "比特汪", "以太喵"):
            self.assertIn(term, joined)

if __name__ == "__main__":
    unittest.main()
