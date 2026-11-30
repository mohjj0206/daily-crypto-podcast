"""Regression tests for emotion-preserving Google TTS chunking."""

import unittest

from media.tts import _split_tts_text


def _identity_ssml(text):
    return text


class TtsEmotionChunkTests(unittest.TestCase):
    def test_emotion_marker_is_carried_to_following_chunks(self):
        text = "[serious]" + ("這是一段需要嚴肅語氣的研究內容，" * 900)
        chunks = _split_tts_text(text, _identity_ssml)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all("[serious]" in chunk for chunk in chunks))
        self.assertTrue(all(len(f"<speak>{chunk}</speak>".encode("utf-8")) <= 4500 for chunk in chunks))

    def test_emotion_switch_survives_chunk_boundary(self):
        text = "[serious]" + ("風險必須審慎解讀，" * 450) + "[debate]" + ("但這個推論真的成立嗎？" * 450)
        chunks = _split_tts_text(text, _identity_ssml)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(any("[serious]" in chunk for chunk in chunks))
        self.assertTrue(any("[debate]" in chunk for chunk in chunks))


if __name__ == "__main__":
    unittest.main()
