"""scripts/azure_free.py 單元測試（不打真 Azure，mock HTTP）。"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import azure_free as af  # noqa: E402


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.ledger = Path(self.td.name) / "usage.jsonl"
        self.env = mock.patch.dict(os.environ, {
            "AZURE_SPEECH_KEY": "x", "AZURE_SPEECH_REGION": "eastasia",
            "AZURE_TRANSLATOR_KEY": "x", "AZURE_TRANSLATOR_REGION": "eastasia",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.td.cleanup()

    def test_missing_secret_skips_not_fails(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            out = af.face_detect("whatever.jpg", ledger=self.ledger)
        self.assertEqual(out["status"], "skipped")
        self.assertIn("AZURE_FACE_KEY", out["reason"])

    def test_warn80_and_stop95(self):
        af.record("translator", 1_700_000, "test", path=self.ledger)
        gate = af.guard("translator", 100, path=self.ledger)
        self.assertEqual(gate["status"], "ok")
        self.assertTrue(gate["warn"])  # 85% >= 80%
        gate = af.guard("translator", 300_000, path=self.ledger)
        self.assertEqual(gate["status"], "skipped")  # 100% >= 95%
        self.assertIn("quota_guard", gate["reason"])

    def test_ledger_monthly_total_and_usage(self):
        af.record("stt", 600, "erchuang", path=self.ledger)
        af.record("stt", 300, "erchuang", path=self.ledger)
        self.assertEqual(af.monthly_used("stt", path=self.ledger), 900)
        rep = af.usage_report(path=self.ledger)
        self.assertEqual(rep["stt"]["quota"], 5 * 3600)
        self.assertFalse(rep["stt"]["warn80"])

    def test_translate_mock_and_ledger(self):
        fake = [{"translations": [{"text": "你好", "to": "zh-Hant"}]}]
        with mock.patch.object(af, "_http_json", return_value=fake) as m:
            out = af.translate_text(["hello"], ledger=self.ledger)
        self.assertEqual(out["translations"], ["你好"])
        self.assertIn("api.cognitive.microsofttranslator.com",
                      m.call_args[0][0])
        self.assertEqual(af.monthly_used("translator", path=self.ledger), 5)

    def test_face_detect_rect_only(self):
        with mock.patch.dict(os.environ, {
                "AZURE_FACE_KEY": "x",
                "AZURE_FACE_ENDPOINT": "https://example.cognitiveservices.azure.com"}):
            fake = [{"faceRectangle": {"left": 1, "top": 2,
                                       "width": 30, "height": 40}}]
            with mock.patch.object(af, "_http_json", return_value=fake) as m:
                out = af.face_detect(__file__, ledger=self.ledger)
        self.assertEqual(out["faces"], [{"x": 1, "y": 2, "w": 30, "h": 40}])
        self.assertIn("returnFaceId=false", m.call_args[0][0])

    def test_srt_format(self):
        srt = af.segments_to_srt(
            [{"start": 1.5, "end": 3.25, "text": "hello"}])
        self.assertIn("00:00:01,500 --> 00:00:03,250", srt)
        self.assertIn("hello", srt)

    def test_stt_chunks_and_segments(self):
        fake = {"RecognitionStatus": "Success", "Offset": 0,
                "Duration": 20_000_000,
                "NBest": [{"Display": "What's the weather like?",
                           "Confidence": 0.95}]}
        with mock.patch.object(af, "_wav_seconds", return_value=2.0), \
                mock.patch.object(af, "_to_wav16k"), \
                mock.patch.object(af, "_http_json", return_value=fake), \
                mock.patch.object(Path, "read_bytes", return_value=b"wav"):
            out = af.stt_file("clip.wav", ledger=self.ledger)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["segments"][0]["text"],
                         "What's the weather like?")
        self.assertEqual(af.monthly_used("stt", path=self.ledger), 2.0)


if __name__ == "__main__":
    unittest.main()
