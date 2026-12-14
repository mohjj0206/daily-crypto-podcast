"""Azure zh-TW TTS provider + Google fallback contract tests (mocked network)."""
import base64
import io
import json
import os
import unittest
import urllib.error
from unittest import mock

from media.tts import (
    AZURE_VOICE_PROFILE,
    BOOK_TTS_PROFILE,
    DAILY_TTS_PROFILE,
    _resolve_voice_settings,
    synth_audio_segment,
)
from scripts.voice_text import build_ssml_inner


def _identity(text):
    return text


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class AzureProviderTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        import media.tts as tts
        from media import azure_budget
        tts._azure_disabled_reason = None
        tts._azure_retry_policy = azure_budget.RetryPolicy()
        tts._azure_ledger = None
        self._tmp = tempfile.mkdtemp(prefix="tts-test-")
        self._env = mock.patch.dict(os.environ, {
            "TTS_CACHE_DIR": os.path.join(self._tmp, "cache"),
            "AZURE_USAGE_LEDGER": os.path.join(self._tmp, "usage.jsonl"),
            "TEST_MODE": "false", "USE_AZURE_TTS": "false"})
        self._env.start()
        self.addCleanup(self._env.stop)
        self.addCleanup(setattr, tts, "_azure_disabled_reason", None)
        self.addCleanup(setattr, tts, "_azure_ledger", None)

    def _synth(self, env, urlopen_side_effect):
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(req)
            return urlopen_side_effect(req)

        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch("media.tts.urllib.request.urlopen", fake_urlopen), \
                mock.patch("media.tts.subprocess.check_output", return_value=b"3.5\n"), \
                mock.patch("media.tts.time.sleep", lambda *_: None):
            result = synth_audio_segment(
                (0, ("女", "[excited]比特幣突破十萬美元，真的嗎？")),
                "/tmp/azure_test_seg",
                _identity, _identity, _identity, build_ssml_inner,
                voice_profile=DAILY_TTS_PROFILE,
            )
        return result, calls

    def test_voices_and_rates(self):
        self.assertEqual(AZURE_VOICE_PROFILE["female"], "zh-TW-HsiaoChenNeural")
        self.assertEqual(AZURE_VOICE_PROFILE["male"], "zh-TW-YunJheNeural")
        self.assertEqual(DAILY_TTS_PROFILE["azure_rate_percent"], 22)
        self.assertEqual(BOOK_TTS_PROFILE["azure_rate_percent"], 8)
        female = _resolve_voice_settings("女", DAILY_TTS_PROFILE)
        self.assertEqual(female["azure_voice"], "zh-TW-HsiaoChenNeural")
        with mock.patch.dict(os.environ, {"TTS_RATE_PROFILE": "book"}):
            book = _resolve_voice_settings("男", DAILY_TTS_PROFILE)
        self.assertEqual(book["azure_rate_percent"], 8)
        self.assertEqual(book["speaking_rate"], 1.0)

    def test_azure_primary_ssml(self):
        env = {"AZURE_SPEECH_KEY": "test-key", "AZURE_SPEECH_REGION": "eastasia",
               "GOOGLE_TTS_KEY": "g-key"}
        result, calls = self._synth(env, lambda req: _FakeResponse(b"ID3fake-mp3"))
        self.assertEqual(len(calls), 1)
        req = calls[0]
        self.assertIn("eastasia.tts.speech.microsoft.com", req.full_url)
        body = req.data.decode("utf-8")
        self.assertIn("zh-TW-HsiaoChenNeural", body)
        self.assertIn("rate='+22%'", body)
        self.assertIn("<break", body)  # emotion/pauses preserved
        self.assertNotIn('rate="1', body)  # no Google-style bare percent rates
        self.assertEqual(result[3], 3.5)

    def test_azure_429_falls_back_to_google(self):
        env = {"AZURE_SPEECH_KEY": "test-key", "AZURE_SPEECH_REGION": "eastasia",
               "GOOGLE_TTS_KEY": "g-key"}
        google_payload = json.dumps(
            {"audioContent": base64.b64encode(b"google-mp3").decode()}
        ).encode()

        def side_effect(req):
            if "microsoft.com" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 429, "quota", {}, io.BytesIO(b""))
            return _FakeResponse(google_payload)

        result, calls = self._synth(env, side_effect)
        # 額度紀律（2026-12-15）：429 單段最多重試 1 次（共 2 次請求），
        # 之後切 Google 一次，不無限制重打 Azure。
        self.assertEqual(len(calls), 3)
        self.assertIn("googleapis.com", calls[-1].full_url)
        self.assertEqual(result[3], 3.5)

    def test_no_azure_key_uses_google(self):
        env = {"AZURE_SPEECH_KEY": "", "GOOGLE_TTS_KEY": "g-key"}
        google_payload = json.dumps(
            {"audioContent": base64.b64encode(b"google-mp3").decode()}
        ).encode()
        result, calls = self._synth(env, lambda req: _FakeResponse(google_payload))
        self.assertEqual(len(calls), 1)
        self.assertIn("googleapis.com", calls[0].full_url)


    def test_test_mode_never_calls_azure(self):
        # test_mode 預設不用 Azure（額度紀律），直接 Google
        env = {"AZURE_SPEECH_KEY": "test-key", "GOOGLE_TTS_KEY": "g-key",
               "TEST_MODE": "true"}
        google_payload = json.dumps(
            {"audioContent": base64.b64encode(b"google-mp3").decode()}
        ).encode()
        result, calls = self._synth(env, lambda req: _FakeResponse(google_payload))
        self.assertEqual(len(calls), 1)
        self.assertIn("googleapis.com", calls[0].full_url)

    def test_cache_hit_zero_calls(self):
        # 同一句第二次合成命中逐段快取，零 API 呼叫（零 Azure 額度）
        env = {"AZURE_SPEECH_KEY": "test-key", "GOOGLE_TTS_KEY": "g-key"}
        result, calls = self._synth(env, lambda req: _FakeResponse(b"ID3fake-mp3"))
        self.assertEqual(len(calls), 1)
        result2, calls2 = self._synth(env, lambda req: _FakeResponse(b"ID3fake-mp3"))
        self.assertEqual(len(calls2), 0)
        self.assertEqual(result2[3], 3.5)


if __name__ == "__main__":
    unittest.main()
