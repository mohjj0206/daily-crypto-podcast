"""Offline regression tests for YouTube upload validation helpers."""

import os
import tempfile
import unittest
from unittest import mock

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

    def test_shorts_upload_rejects_landscape_before_test_or_live_upload(self):
        with mock.patch(
            "youtube_uploader.verify_media_output",
            side_effect=RuntimeError("Rendered video dimensions mismatch"),
        ) as verify:
            with self.assertRaisesRegex(RuntimeError, "dimensions mismatch"):
                youtube_uploader.upload_short_video(
                    None, "landscape.mp4", "PREVIEW_NO_UPLOAD",
                    0, 0, "2026-12-05", short_title="Test #Shorts",
                )
        verify.assert_called_once_with(
            "landscape.mp4", require_audio=True, expected_dimensions=(1080, 1920)
        )

    def test_youtube_client_respects_caller_upload_default(self):
        with mock.patch("youtube_uploader.is_test_mode", return_value=False), \
             mock.patch("youtube_uploader.youtube_upload_enabled", return_value=False) as enabled:
            self.assertIsNone(youtube_uploader.build_youtube_client(default=True))
        enabled.assert_called_once_with(default=True)

    def test_main_upload_can_preserve_programme_specific_publish_policy(self):
        youtube = mock.Mock()
        with mock.patch("youtube_uploader._write_metadata") as metadata, \
             mock.patch("youtube_uploader._insert_video", return_value="topic-video-id") as insert, \
             mock.patch("youtube_uploader._print_studio_links"), \
             mock.patch("youtube_uploader.upload_thumbnail") as thumbnail, \
             mock.patch("youtube_uploader.publish_comment") as comment, \
             mock.patch("youtube_uploader.add_video_to_playlist") as playlist:
            result = youtube_uploader.upload_main_video(
                youtube,
                video_path="output_topic.mp4",
                thumb_path="thumb_topic.jpg",
                title="Special Topic",
                description="Topic description",
                tags=["BTC", "Special Topic"],
                show_dca=False,
                cur_p=0,
                btc_pct=0.0,
                fng_num=0,
                is_test=False,
                privacy_status="unlisted",
                publish_engagement=False,
                add_to_playlist=False,
                asset="Special Topic",
            )
        self.assertEqual(result, "topic-video-id")
        metadata.assert_called_once_with("Special Topic", "Special Topic", "Topic description", "w")
        insert.assert_called_once_with(
            youtube, "output_topic.mp4", "Special Topic", "Topic description",
            ["BTC", "Special Topic"], "Special Topic", privacy_status="unlisted",
        )
        thumbnail.assert_called_once_with(
            youtube, "topic-video-id", "thumb_topic.jpg", asset="封面縮圖"
        )
        comment.assert_not_called()
        playlist.assert_not_called()

    def test_shared_insert_uses_requested_privacy_and_confirms_upload(self):
        youtube = mock.Mock()
        request = mock.Mock()
        request.next_chunk.return_value = (None, {"id": "aB3_xYz-901", "status": {"uploadStatus": "uploaded"}})
        youtube.videos.return_value.insert.return_value = request
        youtube.videos.return_value.list.return_value.execute.return_value = {
            "items": [{"status": {"uploadStatus": "uploaded"}, "processingDetails": {"processingStatus": "succeeded"}}]
        }
        with mock.patch("youtube_uploader.MediaFileUpload", return_value="media"):
            video_id = youtube_uploader._insert_video(
                youtube, "main.mp4", "Test", "Description", ["BTC"],
                asset="主片", privacy_status="public",
            )
        self.assertEqual(video_id, "aB3_xYz-901")
        body = youtube.videos.return_value.insert.call_args.kwargs["body"]
        self.assertEqual(body["status"]["privacyStatus"], "public")

    def test_shared_insert_rejects_invalid_privacy_before_api_call(self):
        youtube = mock.Mock()
        with self.assertRaisesRegex(ValueError, "隱私狀態"):
            youtube_uploader._insert_video(
                youtube, "main.mp4", "Test", "Description", [], privacy_status="friends"
            )
        youtube.videos.assert_not_called()

    def test_shared_thumbnail_and_comment_services(self):
        youtube = mock.Mock()
        with tempfile.TemporaryDirectory() as directory:
            thumb = os.path.join(directory, "thumb.jpg")
            with open(thumb, "wb") as handle:
                handle.write(b"image")
            with mock.patch("youtube_uploader.MediaFileUpload", return_value="media"):
                self.assertTrue(youtube_uploader.upload_thumbnail(youtube, "aB3_xYz-901", thumb))
        youtube.thumbnails.return_value.set.return_value.execute.assert_called_once()
        self.assertTrue(youtube_uploader.publish_comment(
            youtube, "aB3_xYz-901", "New episode", append_ledger_url=True
        ))
        comment_body = youtube.commentThreads.return_value.insert.call_args.kwargs["body"]
        text = comment_body["snippet"]["topLevelComment"]["snippet"]["textOriginal"]
        self.assertIn(youtube_uploader.LEDGER_URL, text)

    def test_shared_playlist_service_supports_existing_and_tutorial_lists(self):
        youtube = mock.Mock()
        with mock.patch("youtube_uploader._resolve_playlist_id", return_value="PL_DAILY"):
            self.assertEqual(youtube_uploader.add_video_to_playlist(youtube, "aB3_xYz-901"), "PL_DAILY")
        with mock.patch("youtube_uploader._playlist_by_title", return_value="PL_TUTORIAL"):
            self.assertEqual(youtube_uploader.add_video_to_playlist(
                youtube, "aB3_xYz-901", playlist_title="Tutorial", create_if_missing=True
            ), "PL_TUTORIAL")
    def test_episode_upload_forwards_main_publish_policy(self):
        youtube = object()
        with mock.patch(
            "youtube_uploader.upload_main_video", return_value="topic-video-id"
        ) as upload_main, mock.patch("builtins.print"):
            result = youtube_uploader.upload_episode_outputs(
                youtube,
                main_video_path="output_topic.mp4",
                thumb_path="thumb_topic.jpg",
                main_title="Special Topic",
                main_description="Description",
                tags=["BTC"],
                show_dca=False,
                cur_p=0,
                btc_pct=0.0,
                fng_num=0,
                is_test=False,
                privacy_status="unlisted",
                publish_engagement=False,
                add_to_playlist=False,
                main_asset="Special Topic",
            )
        self.assertEqual(result["main_video_id"], "topic-video-id")
        self.assertEqual(
            upload_main.call_args.kwargs,
            {
                "video_path": "output_topic.mp4",
                "thumb_path": "thumb_topic.jpg",
                "title": "Special Topic",
                "description": "Description",
                "tags": ["BTC"],
                "show_dca": False,
                "cur_p": 0,
                "btc_pct": 0.0,
                "fng_num": 0,
                "is_test": False,
                "privacy_status": "unlisted",
                "publish_engagement": False,
                "add_to_playlist": False,
                "asset": "Special Topic",
                "thumbnail_asset": "封面縮圖",
            },
        )

    def test_episode_upload_keeps_main_success_when_optional_shorts_fails(self):
        with mock.patch(
            "youtube_uploader.upload_main_video", return_value="aB3_xYz-901"
        ) as upload_main, mock.patch(
            "youtube_uploader.upload_short_video",
            side_effect=RuntimeError("portrait validation failed"),
        ) as upload_short, mock.patch("builtins.print"):
            result = youtube_uploader.upload_episode_outputs(
                object(),
                main_video_path="main.mp4",
                thumb_path="thumb.jpg",
                main_title="Episode",
                main_description="Description",
                tags=["BTC"],
                show_dca=False,
                cur_p=0,
                btc_pct=0.0,
                fng_num=0,
                is_test=False,
                short_video_path="short.mp4",
                short_title="Episode #Shorts",
                today_str="2026-12-05",
            )
        self.assertEqual(result["main_video_id"], "aB3_xYz-901")
        self.assertIsNone(result["short_video_id"])
        self.assertFalse(result["short_uploaded"])
        upload_main.assert_called_once()
        upload_short.assert_called_once()

    def test_episode_upload_skips_optional_shorts_when_no_short_artifact(self):
        with mock.patch(
            "youtube_uploader.upload_main_video", return_value="aB3_xYz-901"
        ) as upload_main, mock.patch(
            "youtube_uploader.upload_short_video"
        ) as upload_short, mock.patch("builtins.print"):
            result = youtube_uploader.upload_episode_outputs(
                object(),
                main_video_path="main.mp4",
                thumb_path="thumb.jpg",
                main_title="Episode",
                main_description="Description",
                tags=["BTC"],
                show_dca=False,
                cur_p=0,
                btc_pct=0.0,
                fng_num=0,
                is_test=False,
                short_video_path=None,
            )
        self.assertEqual(result["main_video_id"], "aB3_xYz-901")
        self.assertIsNone(result["short_video_id"])
        upload_main.assert_called_once()
        upload_short.assert_not_called()

    def test_auth_error_detection_distinguishes_expired_credentials(self):
        self.assertTrue(youtube_uploader._is_auth_error(RuntimeError("invalid_grant")))
        self.assertTrue(youtube_uploader._is_auth_error(RuntimeError("Invalid Credentials")))
        self.assertFalse(youtube_uploader._is_auth_error(RuntimeError("temporary network error")))


if __name__ == "__main__":
    unittest.main()
