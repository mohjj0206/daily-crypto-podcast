"""Offline tests for the YouTube preview preflight."""
import json
import os
import tempfile
import unittest
from unittest import mock
import publish_preview_to_youtube

class PublishPreviewPreflightTests(unittest.TestCase):
    def _probe_result(self, streams=None, duration=12.5):
        return mock.Mock(stdout=json.dumps({"streams": streams if streams is not None else [{"codec_type":"video","width":1920,"height":1080},{"codec_type":"audio"}], "format":{"duration":str(duration)}}), stderr="")

    def test_valid_bundle_checks_main_short_and_thumbnail(self):
        with tempfile.TemporaryDirectory() as directory:
            main=os.path.join(directory,"main.mp4"); short=os.path.join(directory,"short.mp4"); thumb=os.path.join(directory,"thumb.jpg")
            for path in (main,short,thumb):
                with open(path,"wb") as handle: handle.write(b"test")
            bundle={"pipeline_type":"story","main_video_path":main,"short_video_path":short,"thumb_path":thumb,"main_title":"Mini Story","tags":["crypto"],"qa_report_path":"production_qa_report.json"}
            portrait_short = self._probe_result(streams=[{"codec_type":"video","width":1080,"height":1920},{"codec_type":"audio"}])
            with mock.patch("publish_preview_to_youtube.require_publish_ready", return_value={"technical_status":"passed"}) as qa, mock.patch("media.ffmpeg_utils.subprocess.run",side_effect=[self._probe_result(),portrait_short]) as probe:
                self.assertIs(publish_preview_to_youtube._validate_bundle(bundle),bundle)
                self.assertEqual(probe.call_count,2)
                qa.assert_called_once_with("production_qa_report.json", pipeline="story")

    def test_valid_landscape_main_does_not_allow_landscape_shorts_upload(self):
        with tempfile.TemporaryDirectory() as directory:
            main = os.path.join(directory, "main.mp4")
            short = os.path.join(directory, "short.mp4")
            for path in (main, short):
                with open(path, "wb") as handle:
                    handle.write(b"test")
            bundle = {
                "pipeline_type": "story", "main_video_path": main,
                "short_video_path": short, "main_title": "Mini Story",
                "tags": ["crypto"], "qa_report_path": "production_qa_report.json",
            }
            with mock.patch(
                "publish_preview_to_youtube.require_publish_ready",
                return_value={"technical_status": "passed"},
            ), mock.patch(
                "media.ffmpeg_utils.subprocess.run",
                side_effect=[self._probe_result(), self._probe_result()],
            ) as probe:
                with self.assertRaisesRegex(ValueError, "dimensions mismatch.*1920x1080"):
                    publish_preview_to_youtube._validate_bundle(bundle)
            self.assertEqual(probe.call_count, 2)

    def test_bundle_rejects_missing_qa_report_before_any_media_or_youtube_work(self):
        with tempfile.TemporaryDirectory() as directory:
            main = os.path.join(directory, "main.mp4")
            with open(main, "wb") as handle:
                handle.write(b"test")
            bundle = {
                "pipeline_type": "daily",
                "main_video_path": main,
                "main_title": "Daily",
            }
            with mock.patch("publish_preview_to_youtube.require_publish_ready") as qa, \
                 mock.patch("publish_preview_to_youtube._probe_video") as probe:
                with self.assertRaisesRegex(ValueError, "缺少 qa_report_path"):
                    publish_preview_to_youtube._validate_bundle(bundle)
                qa.assert_not_called()
                probe.assert_not_called()

    def test_bundle_rejects_unknown_pipeline_and_missing_main_file(self):
        with self.assertRaisesRegex(ValueError,"pipeline_type"): publish_preview_to_youtube._validate_bundle({"pipeline_type":"unknown"})
        with mock.patch("publish_preview_to_youtube.require_publish_ready", return_value={"technical_status":"passed"}):
            with self.assertRaises(FileNotFoundError): publish_preview_to_youtube._validate_bundle({"pipeline_type":"daily","main_video_path":"missing.mp4","main_title":"Daily","qa_report_path":"production_qa_report.json"})

    def test_probe_rejects_missing_audio_and_invalid_duration(self):
        with tempfile.TemporaryDirectory() as directory:
            path=os.path.join(directory,"main.mp4")
            with open(path,"wb") as handle: handle.write(b"test")
            with mock.patch("media.ffmpeg_utils.subprocess.run",return_value=self._probe_result(streams=[{"codec_type":"video"}])):
                with self.assertRaisesRegex(ValueError,"共用影音驗收"): publish_preview_to_youtube._probe_video(path,"主片")
            with mock.patch("media.ffmpeg_utils.subprocess.run",return_value=self._probe_result(duration=0)):
                with self.assertRaisesRegex(ValueError,"共用影音驗收"): publish_preview_to_youtube._probe_video(path,"主片")

    def test_probe_fails_clearly_when_ffprobe_is_unavailable(self):
        with tempfile.TemporaryDirectory() as directory:
            path=os.path.join(directory,"main.mp4")
            with open(path,"wb") as handle: handle.write(b"test")
            with mock.patch("media.ffmpeg_utils.subprocess.run",side_effect=FileNotFoundError("ffprobe")):
                with self.assertRaisesRegex(ValueError,"共用影音驗收"): publish_preview_to_youtube._probe_video(path,"主片")

    def test_disabled_shorts_do_not_block_main_publish_preflight(self):
        with tempfile.TemporaryDirectory() as directory:
            main=os.path.join(directory,"main.mp4")
            with open(main,"wb") as handle: handle.write(b"test")
            bundle={"pipeline_type":"daily","main_video_path":main,"short_video_path":os.path.join(directory,"missing-short.mp4"),"main_title":"Daily","qa_report_path":"production_qa_report.json"}
            with mock.patch.dict(os.environ,{"UPLOAD_SHORTS":"false"}):
                with mock.patch("publish_preview_to_youtube.require_publish_ready", return_value={"technical_status":"passed"}), mock.patch("media.ffmpeg_utils.subprocess.run",return_value=self._probe_result()) as probe:
                    self.assertIs(publish_preview_to_youtube._validate_bundle(bundle),bundle)
                    self.assertEqual(probe.call_count,1)

if __name__ == "__main__":
    unittest.main()
