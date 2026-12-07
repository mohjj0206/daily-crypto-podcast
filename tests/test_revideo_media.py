import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from media.revideo_renderer import _copy_media


class RevideoMediaNormalizationTests(unittest.TestCase):
    def test_video_is_normalized_to_silent_h264_mp4_and_vite_url(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            engine = root / "revideo_engine"
            source = root / "source.webm"
            source.write_bytes(b"source-video")

            def fake_ffmpeg(command, **kwargs):
                self.assertIn("libx264", command)
                self.assertIn("-an", command)
                self.assertIn("+faststart", command)
                self.assertEqual(command[command.index("-map") + 1], "0:v:0")
                Path(command[-1]).write_bytes(b"x" * 2048)

            with patch("media.revideo_renderer.subprocess.run", side_effect=fake_ffmpeg) as run:
                url = _copy_media(engine, str(source))
                self.assertEqual(url, "/production-assets/" + url.rsplit("/", 1)[-1])
                self.assertTrue(url.endswith(".mp4"))
                staged = engine / "public" / url.lstrip("/")
                self.assertTrue(staged.is_file())
                self.assertGreater(staged.stat().st_size, 1024)
                self.assertEqual(run.call_count, 1)

                # The content-addressed normalized asset is reused on later scenes.
                self.assertEqual(_copy_media(engine, str(source)), url)
                self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()
