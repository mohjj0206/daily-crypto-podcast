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

    def test_description_removes_control_characters_and_limits_characters(self):
        # YouTube 上限是 5000 個字元，不是 5000 位元組：舊版以 UTF-8 位元組
        # 截斷，中文說明欄約 1,600 字就被切斷（第五輪修正；run 49108840641
        # 的 youtube_metadata.txt 只剩 27% 正是同一行程式造成）。
        description = youtube_uploader._safe_description("BTC\x00分析\n" + "幣" * 2000)
        self.assertNotIn("\x00", description)
        self.assertEqual(len(description), 2006)
        self.assertTrue(description.startswith("BTC分析"))

    def test_description_truncates_to_five_thousand_characters(self):
        description = youtube_uploader._safe_description("幣" * 6000)
        self.assertEqual(len(description), 5000)
        self.assertLessEqual(len(description.encode("utf-8")), 5000 * 3)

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

    def test_main_upload_uses_explicit_preview_comment_and_ledger_policy(self):
        youtube = object()
        with mock.patch("youtube_uploader._write_metadata"), \
             mock.patch("youtube_uploader._insert_video", return_value="aB3_xYz-901"), \
             mock.patch("youtube_uploader.upload_thumbnail"), \
             mock.patch("youtube_uploader.publish_comment") as comment, \
             mock.patch("youtube_uploader.add_video_to_playlist"), \
             mock.patch("youtube_uploader._print_studio_links"):
            result = youtube_uploader.upload_main_video(
                youtube,
                video_path="preview_main.mp4",
                thumb_path="preview.jpg",
                title="Preview",
                description="Description",
                tags=["BTC"],
                show_dca=False,
                cur_p=0,
                btc_pct=0.0,
                fng_num=0,
                is_test=False,
                publish_engagement=True,
                engagement_comment="本集補充資訊",
                comment_asset="置頂留言",
                add_to_playlist=False,
            )
        self.assertEqual(result, "aB3_xYz-901")
        comment.assert_called_once_with(
            youtube,
            "aB3_xYz-901",
            "本集補充資訊",
            asset="置頂留言",
        )

    def test_episode_upload_forwards_explicit_comment_policy(self):
        with mock.patch(
            "youtube_uploader.upload_main_video", return_value="aB3_xYz-901"
        ) as upload_main, mock.patch("builtins.print"):
            result = youtube_uploader.upload_episode_outputs(
                object(),
                main_video_path="preview_main.mp4",
                thumb_path="preview.jpg",
                main_title="Preview",
                main_description="Description",
                tags=["BTC"],
                show_dca=False,
                cur_p=0,
                btc_pct=0.0,
                fng_num=0,
                is_test=False,
                publish_engagement=True,
                engagement_comment="本集補充資訊",
                comment_asset="置頂留言",
                add_to_playlist=True,
            )
        self.assertEqual(result["main_video_id"], "aB3_xYz-901")
        self.assertEqual(upload_main.call_args.kwargs["engagement_comment"], "本集補充資訊")
        self.assertNotIn("append_ledger_url", upload_main.call_args.kwargs)
        self.assertEqual(upload_main.call_args.kwargs["comment_asset"], "置頂留言")

    def test_shared_insert_uses_requested_privacy_and_confirms_upload(self):
        youtube = mock.Mock()
        request = mock.Mock()
        request.next_chunk.return_value = (None, {"id": "aB3_xYz-901", "status": {"uploadStatus": "uploaded"}})
        youtube.videos.return_value.insert.return_value = request
        youtube.videos.return_value.list.return_value.execute.return_value = {
            "items": [{"status": {"uploadStatus": "uploaded"}, "processingDetails": {"processingStatus": "succeeded"}}]
        }
        # 公開上傳有舊產物閘門（Mo 2026-12-17）：無產出戳記一律擋下。
        # 比照產線帶上新鮮戳記，測的才是 insert 的 privacy 傳遞。
        from datetime import datetime, timezone

        fresh_stamp = datetime.now(timezone.utc).isoformat()
        with mock.patch("youtube_uploader.MediaFileUpload", return_value="media"), \
                mock.patch.dict(os.environ, {"ARTIFACT_PRODUCED_AT": fresh_stamp}):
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
            youtube, "aB3_xYz-901", "New episode"
        ))
        comment_body = youtube.commentThreads.return_value.insert.call_args.kwargs["body"]
        text = comment_body["snippet"]["topLevelComment"]["snippet"]["textOriginal"]
        self.assertEqual(text, "New episode")
        self.assertNotIn("http", text)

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
                "engagement_comment": None,
                "comment_asset": "互動留言",
            },
        )

    def test_short_upload_can_be_published_standalone_without_a_main_video(self):
        youtube = object()
        with mock.patch("youtube_uploader.verify_media_output") as verify, \
             mock.patch("youtube_uploader.youtube_upload_enabled", return_value=True), \
             mock.patch("youtube_uploader._write_metadata") as metadata, \
             mock.patch("youtube_uploader._insert_video", return_value="shortVideo02") as insert, \
             mock.patch("youtube_uploader._print_studio_links"):
            result = youtube_uploader.upload_short_video(
                youtube,
                "daily_short.mp4",
                None,
                0,
                0,
                "2026-12-08",
                short_title="今日加密市場核心焦點 #Shorts",
                description="獨立短片，今日主片未通過製作驗收，暫無主片連結。",
                asset="Daily Shorts standalone",
            )
        self.assertEqual(result, "shortVideo02")
        verify.assert_called_once_with(
            "daily_short.mp4", require_audio=True, expected_dimensions=(1080, 1920)
        )
        metadata.assert_called_once_with(
            "Daily Shorts standalone",
            "今日加密市場核心焦點 #Shorts",
            "獨立短片，今日主片未通過製作驗收，暫無主片連結。",
            "a",
        )
        self.assertEqual(insert.call_args.args[1], "daily_short.mp4")
        self.assertNotIn("None", insert.call_args.args[3])

    def test_short_upload_accepts_programme_specific_metadata_and_privacy(self):
        youtube = object()
        description_template = "完整教學：{main_video_url}\\n#幣看深潛"
        with mock.patch("youtube_uploader.verify_media_output") as verify, \
             mock.patch("youtube_uploader.youtube_upload_enabled", return_value=True), \
             mock.patch("youtube_uploader._write_metadata") as metadata, \
             mock.patch("youtube_uploader._insert_video", return_value="short-video-id") as insert, \
             mock.patch("youtube_uploader._print_studio_links"):
            result = youtube_uploader.upload_short_video(
                youtube,
                "tutorial_short.mp4",
                "aB3_xYz-901",
                0,
                0,
                "",
                short_title="EP01 精華 #Shorts",
                description=description_template,
                tags=["Shorts", "幣看深潛"],
                asset="教學Shorts",
                privacy_status="unlisted",
            )
        expected_description = "完整教學：https://www.youtube.com/watch?v=aB3_xYz-901\\n#幣看深潛"
        self.assertEqual(result, "short-video-id")
        verify.assert_called_once_with(
            "tutorial_short.mp4", require_audio=True, expected_dimensions=(1080, 1920)
        )
        metadata.assert_called_once_with(
            "教學Shorts", "EP01 精華 #Shorts", expected_description, "a"
        )
        insert.assert_called_once_with(
            youtube,
            "tutorial_short.mp4",
            "EP01 精華 #Shorts",
            expected_description,
            ["Shorts", "幣看深潛"],
            "教學Shorts",
            privacy_status="unlisted",
        )

    def test_episode_upload_forwards_optional_short_and_playlist_policy(self):
        order = []
        youtube = object()

        def upload_main(*args, **kwargs):
            order.append("main")
            self.assertFalse(kwargs["add_to_playlist"])
            return "aB3_xYz-901"

        def upload_short(*args, **kwargs):
            order.append("short")
            self.assertEqual(kwargs["description"], "完整教學：{main_video_url}")
            self.assertEqual(kwargs["tags"], ["Shorts", "幣看深潛"])
            self.assertEqual(kwargs["asset"], "教學Shorts")
            self.assertEqual(kwargs["privacy_status"], "unlisted")
            return "short-video-id"

        def add_playlist(*args, **kwargs):
            order.append("playlist")
            self.assertEqual(kwargs["playlist_title"], "Tutorial")
            self.assertTrue(kwargs["create_if_missing"])
            self.assertEqual(kwargs["asset"], "教學播放清單")

        with mock.patch("youtube_uploader.upload_main_video", side_effect=upload_main), \
             mock.patch("youtube_uploader.upload_short_video", side_effect=upload_short), \
             mock.patch("youtube_uploader.add_video_to_playlist", side_effect=add_playlist):
            result = youtube_uploader.upload_episode_outputs(
                youtube,
                main_video_path="tutorial_main.mp4",
                thumb_path="thumb_tutorial.jpg",
                main_title="Tutorial",
                main_description="Tutorial description",
                tags=["幣看深潛"],
                show_dca=False,
                cur_p=0,
                btc_pct=0.0,
                fng_num=0,
                is_test=False,
                short_video_path="tutorial_short.mp4",
                short_title="EP01 精華 #Shorts",
                short_description="完整教學：{main_video_url}",
                short_tags=["Shorts", "幣看深潛"],
                short_asset="教學 Shorts",
                short_upload_asset="教學Shorts",
                add_to_playlist=True,
                playlist_title="Tutorial",
                create_playlist_if_missing=True,
                playlist_asset="教學播放清單",
                playlist_after_shorts=True,
            )
        self.assertEqual(order, ["main", "short", "playlist"])
        self.assertEqual(result["main_video_id"], "aB3_xYz-901")
        self.assertEqual(result["short_video_id"], "short-video-id")
        self.assertTrue(result["short_uploaded"])

    def test_tutorial_upload_uses_shared_episode_lifecycle(self):
        rendered = {
            "output_path": "tutorial_main.mp4",
            "short_path": "tutorial_short.mp4",
            "thumb_path": "thumb_tutorial.jpg",
            "chapters": ["00:00 片頭", "00:15 UTXO"],
            "broll_credits": "素材來源：Pixabay",
        }
        tutorial = {"ep_id": "EP01", "title": "UTXO", "lesson_title": "UTXO 入門"}
        with mock.patch("youtube_uploader.os.path.isfile", return_value=True), \
             mock.patch(
                 "youtube_uploader.upload_episode_outputs",
                 return_value={"main_video_id": "aB3_xYz-901", "short_video_id": None},
             ) as shared:
            result = youtube_uploader.upload_tutorial_video(
                object(), rendered, tutorial, False
            )
        self.assertEqual(result, "aB3_xYz-901")
        kwargs = shared.call_args.kwargs
        self.assertEqual(kwargs["main_video_path"], "tutorial_main.mp4")
        self.assertEqual(kwargs["thumb_path"], "thumb_tutorial.jpg")
        self.assertIn("UTXO 入門", kwargs["main_description"])
        self.assertIn("素材來源：Pixabay", kwargs["main_description"])
        self.assertEqual(kwargs["tags"], ["幣看深潛", "比特幣", "UTXO", "系統教學", "EP01"])
        self.assertEqual(kwargs["short_video_path"], "tutorial_short.mp4")
        self.assertEqual(kwargs["short_title"], "EP01 精華｜UTXO #Shorts")
        self.assertIn("{main_video_url}", kwargs["short_description"])
        self.assertEqual(kwargs["short_tags"], ["Shorts", "幣看深潛"])
        self.assertEqual(kwargs["main_asset"], "教學長片")
        self.assertEqual(kwargs["main_thumbnail_asset"], "教學縮圖")
        self.assertEqual(kwargs["short_upload_asset"], "教學Shorts")
        self.assertEqual(kwargs["playlist_title"], youtube_uploader.PLAYLIST_EVERGREEN)
        self.assertTrue(kwargs["create_playlist_if_missing"])
        self.assertTrue(kwargs["playlist_after_shorts"])
        self.assertFalse(kwargs["publish_engagement"])
        self.assertEqual(kwargs["privacy_status"], "unlisted")

    def test_episode_upload_runs_tutorial_playlist_after_optional_shorts(self):
        events = []
        with mock.patch(
            "youtube_uploader.upload_main_video",
            side_effect=lambda *args, **kwargs: events.append(("main", kwargs)) or "aB3_xYz-901",
        ), mock.patch(
            "youtube_uploader.upload_short_video",
            side_effect=lambda *args, **kwargs: events.append(("short", kwargs)) or "shortVideo01",
        ), mock.patch(
            "youtube_uploader.add_video_to_playlist",
            side_effect=lambda *args, **kwargs: events.append(("playlist", kwargs)) or "PL_EVERGREEN",
        ), mock.patch("builtins.print"):
            result = youtube_uploader.upload_episode_outputs(
                object(),
                main_video_path="tutorial_main.mp4",
                thumb_path="tutorial_thumb.jpg",
                main_title="EP01｜教學",
                main_description="教學長片說明",
                tags=["教學"],
                show_dca=False,
                cur_p=0,
                btc_pct=0.0,
                fng_num=0,
                is_test=False,
                short_video_path="tutorial_short.mp4",
                short_title="EP01 精華 #Shorts",
                short_description="完整教學：{main_video_url}",
                short_tags=["Shorts", "幣看深潛"],
                short_asset="教學 Shorts",
                short_upload_asset="教學Shorts",
                main_asset="教學長片",
                main_thumbnail_asset="教學縮圖",
                playlist_title=youtube_uploader.PLAYLIST_EVERGREEN,
                create_playlist_if_missing=True,
                playlist_asset="教學播放清單",
                playlist_after_shorts=True,
            )
        self.assertEqual(
            [event[0] for event in events],
            ["main", "short", "playlist"],
        )
        self.assertFalse(events[0][1]["add_to_playlist"])
        self.assertEqual(events[0][1]["asset"], "教學長片")
        self.assertEqual(events[1][1]["asset"], "教學Shorts")
        self.assertEqual(events[1][1]["description"], "完整教學：{main_video_url}")
        self.assertEqual(events[1][1]["tags"], ["Shorts", "幣看深潛"])
        self.assertEqual(events[2][1]["playlist_title"], youtube_uploader.PLAYLIST_EVERGREEN)
        self.assertTrue(events[2][1]["create_if_missing"])
        self.assertEqual(result["main_video_id"], "aB3_xYz-901")
        self.assertEqual(result["short_video_id"], "shortVideo01")

    def test_tutorial_playlist_is_added_even_when_optional_shorts_upload_fails(self):
        events = []
        with mock.patch(
            "youtube_uploader.upload_main_video",
            side_effect=lambda *args, **kwargs: "aB3_xYz-901",
        ), mock.patch(
            "youtube_uploader.upload_short_video",
            side_effect=RuntimeError("Shorts upload unavailable"),
        ), mock.patch(
            "youtube_uploader.add_video_to_playlist",
            side_effect=lambda *args, **kwargs: events.append(kwargs) or "PL_EVERGREEN",
        ), mock.patch("builtins.print"):
            result = youtube_uploader.upload_episode_outputs(
                object(),
                main_video_path="tutorial_main.mp4",
                thumb_path="tutorial_thumb.jpg",
                main_title="EP01｜教學",
                main_description="教學",
                tags=["教學"],
                show_dca=False,
                cur_p=0,
                btc_pct=0.0,
                fng_num=0,
                is_test=False,
                short_video_path="tutorial_short.mp4",
                short_title="EP01 精華 #Shorts",
                short_description="完整教學：{main_video_url}",
                playlist_title=youtube_uploader.PLAYLIST_EVERGREEN,
                create_playlist_if_missing=True,
                playlist_after_shorts=True,
            )
        self.assertEqual(result["main_video_id"], "aB3_xYz-901")
        self.assertIsNone(result["short_video_id"])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["playlist_title"], youtube_uploader.PLAYLIST_EVERGREEN)

    def test_short_uploader_accepts_tutorial_specific_description_tags_and_asset(self):
        youtube = object()
        with mock.patch("youtube_uploader.verify_media_output") as verify, \
             mock.patch("youtube_uploader._write_metadata") as metadata, \
             mock.patch("youtube_uploader.youtube_upload_enabled", return_value=True), \
             mock.patch("youtube_uploader._insert_video", return_value="shortVideo01") as insert, \
             mock.patch("youtube_uploader._print_studio_links"):
            result = youtube_uploader.upload_short_video(
                youtube,
                "tutorial_short.mp4",
                "aB3_xYz-901",
                0,
                0,
                "",
                short_title="EP01 精華 #Shorts",
                description="完整教學：{main_video_url}\n\n▶️ 預覽：{short_main_url}",
                tags=["Shorts", "幣看深潛"],
                asset="教學Shorts",
            )
        self.assertEqual(result, "shortVideo01")
        verify.assert_called_once_with(
            "tutorial_short.mp4",
            require_audio=True,
            expected_dimensions=(1080, 1920),
        )
        metadata.assert_called_once_with(
            "教學Shorts",
            "EP01 精華 #Shorts",
            "完整教學：https://www.youtube.com/watch?v=aB3_xYz-901\n\n▶️ 預覽：https://youtu.be/aB3_xYz-901",
            "a",
        )
        insert.assert_called_once_with(
            youtube,
            "tutorial_short.mp4",
            "EP01 精華 #Shorts",
            "完整教學：https://www.youtube.com/watch?v=aB3_xYz-901\n\n▶️ 預覽：https://youtu.be/aB3_xYz-901",
            ["Shorts", "幣看深潛"],
            "教學Shorts",
            privacy_status="unlisted",
        )

    def test_tutorial_upload_wrapper_uses_shared_episode_uploader(self):
        rendered = {
            "output_path": "tutorial_main.mp4",
            "short_path": "tutorial_short.mp4",
            "thumb_path": "tutorial_thumb.jpg",
            "chapters": ["00:00 片頭", "00:15 課程內容"],
            "broll_credits": "\\n\\n🎬 教學素材來源",
        }
        tutorial = {"ep_id": "EP01", "title": "UTXO 入門", "lesson_title": "認識 UTXO"}
        with mock.patch("youtube_uploader.os.path.isfile", return_value=True), \
             mock.patch("youtube_uploader.upload_episode_outputs", return_value={
                 "main_video_id": "aB3_xYz-901",
                 "short_video_id": "shortVideo01",
             }) as shared_upload:
            result = youtube_uploader.upload_tutorial_video(
                object(), rendered, tutorial, False
            )
        self.assertEqual(result, "aB3_xYz-901")
        kwargs = shared_upload.call_args.kwargs
        self.assertEqual(kwargs["main_video_path"], "tutorial_main.mp4")
        self.assertEqual(kwargs["thumb_path"], "tutorial_thumb.jpg")
        self.assertIn("EP01", kwargs["main_title"])
        self.assertIn("認識 UTXO", kwargs["main_description"])
        self.assertIn("🎬 教學素材來源", kwargs["main_description"])
        self.assertEqual(kwargs["tags"], ["幣看深潛", "比特幣", "UTXO", "系統教學", "EP01"])
        self.assertEqual(kwargs["short_title"], "EP01 精華｜UTXO 入門 #Shorts")
        self.assertIn("{main_video_url}", kwargs["short_description"])
        self.assertEqual(kwargs["short_tags"], ["Shorts", "幣看深潛"])
        self.assertEqual(kwargs["short_upload_asset"], "教學Shorts")
        self.assertEqual(kwargs["playlist_title"], youtube_uploader.PLAYLIST_EVERGREEN)
        self.assertTrue(kwargs["create_playlist_if_missing"])
        self.assertTrue(kwargs["playlist_after_shorts"])
        self.assertFalse(kwargs["publish_engagement"])

    def test_tutorial_upload_wrapper_keeps_test_mode_without_short_metadata_append(self):
        rendered = {
            "output_path": "tutorial_main.mp4",
            "short_path": "tutorial_short.mp4",
            "thumb_path": "tutorial_thumb.jpg",
            "chapters": ["00:00 片頭"],
        }
        with mock.patch("youtube_uploader._write_metadata") as metadata, \
             mock.patch("youtube_uploader.upload_episode_outputs") as shared_upload, \
             mock.patch("builtins.print"):
            result = youtube_uploader.upload_tutorial_video(
                None, rendered, {"ep_id": "EP02", "title": "教學"}, True
            )
        self.assertEqual(result, "TEST_TUTORIAL_VIDEO_ID")
        metadata.assert_called_once()
        self.assertEqual(metadata.call_args.args[0], "教學長片")
        shared_upload.assert_not_called()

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


    def test_upload_status_polls_until_youtube_processing_succeeds(self):
        youtube = mock.Mock()
        youtube.videos.return_value.list.return_value.execute.side_effect = [
            {"items": [{
                "status": {"uploadStatus": "uploaded"},
                "processingDetails": {"processingStatus": "processing"},
            }]},
            {"items": [{
                "status": {"uploadStatus": "uploaded"},
                "processingDetails": {"processingStatus": "succeeded"},
            }]},
        ]
        with mock.patch("youtube_uploader.time.sleep") as sleep, \
             mock.patch("builtins.print"):
            result = youtube_uploader._confirm_upload_status(
                youtube, "aB3_xYz-901", "主片",
                wait_seconds=30, poll_interval_seconds=2,
            )
        self.assertEqual(result, "aB3_xYz-901")
        self.assertEqual(youtube.videos.return_value.list.call_count, 2)
        sleep.assert_called_once_with(2)

    def test_upload_status_timeout_reports_pending_without_marking_upload_failed(self):
        youtube = mock.Mock()
        youtube.videos.return_value.list.return_value.execute.return_value = {
            "items": [{
                "status": {"uploadStatus": "uploaded"},
                "processingDetails": {"processingStatus": "processing"},
            }]
        }
        with mock.patch("builtins.print") as output:
            result = youtube_uploader._confirm_upload_status(
                youtube, "aB3_xYz-901", "主片", wait_seconds=0,
            )
        self.assertEqual(result, "aB3_xYz-901")
        self.assertTrue(any(
            "[YouTube Processing Pending]" in str(call)
            for call in output.call_args_list
        ))

    def test_upload_status_fails_when_youtube_reports_processing_failure(self):
        youtube = mock.Mock()
        youtube.videos.return_value.list.return_value.execute.return_value = {
            "items": [{
                "status": {"uploadStatus": "uploaded"},
                "processingDetails": {
                    "processingStatus": "failed",
                    "processingFailureReason": "codec",
                },
            }]
        }
        with mock.patch("youtube_uploader._fail_upload", side_effect=RuntimeError("processing failed")) as fail:
            with self.assertRaisesRegex(RuntimeError, "processing failed"):
                youtube_uploader._confirm_upload_status(
                    youtube, "aB3_xYz-901", "主片", wait_seconds=0,
                )
        fail.assert_called_once()



if __name__ == "__main__":
    unittest.main()
