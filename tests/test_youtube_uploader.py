"""Offline regression tests for YouTube upload validation helpers."""

import unittest

import youtube_uploader


class YouTubeUploaderHelperTests(unittest.TestCase):
    def test_video_id_requires_exactly_eleven_url_safe_characters(self):
        self.assertTrue(youtube_uploader.is_real_video_id("aB3_xYz-901"))
        self.assertFalse(youtube_uploader.is_real_video_id("short"))
        self.assertFalse(youtube_uploader.is_real_video_id("aB3_xYz-901!"))
        self.assertFalse(youtube_uploader.is_real_video_id(None))

    def test_title_removes_angle_brackets_and_respects_limit(self):
        title = youtube_uploader._safe_title("  <BTC> 深度分析 " + "字" * 110)
        self.assertNotIn("<", title)
        self.assertNotIn(">", title)
        self.assertEqual(len(title), 95)
        self.assertTrue(title.startswith("BTC"))

    def test_tags_skip_empty_values_and_stay_within_budget(self):
        tags = youtube_uploader._safe_tags([" BTC ", "", "<ETH>", "x" * 500, "後續標籤"])
        self.assertEqual(tags, ["BTC", "ETH"])
        self.assertLessEqual(len(",".join(tags)), 450)

    def test_description_removes_control_characters_and_limits_utf8_bytes(self):
        description = youtube_uploader._safe_description("BTC\x00分析\n" + "幣" * 2000)
        self.assertNotIn("\x00", description)
        self.assertLessEqual(len(description.encode("utf-8")), 5000)
        self.assertTrue(description.startswith("BTC分析"))

    def test_auth_error_detection_distinguishes_expired_credentials(self):
        self.assertTrue(youtube_uploader._is_auth_error(RuntimeError("invalid_grant")))
        self.assertTrue(youtube_uploader._is_auth_error(RuntimeError("Invalid Credentials")))
        self.assertFalse(youtube_uploader._is_auth_error(RuntimeError("temporary network error")))


if __name__ == "__main__":
    unittest.main()
