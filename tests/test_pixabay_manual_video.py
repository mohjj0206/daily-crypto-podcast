import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import pixabay_manual_video as pixabay


class FakeResponse:
    def __init__(self, payload, headers=None):
        self.payload = payload
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        if isinstance(self.payload, bytes):
            if size < 0:
                value, self.payload = self.payload, b""
                return value
            value, self.payload = self.payload[:size], self.payload[size:]
            return value
        value, self.payload = self.payload, b""
        return value


class PixabayManualVideoTests(unittest.TestCase):
    def test_parse_canonical_pixabay_video_urls(self):
        self.assertEqual(
            pixabay.parse_pixabay_video_url(
                "https://pixabay.com/videos/reading-list-at-library-library-book-122230/"
            ),
            "122230",
        )
        self.assertEqual(
            pixabay.parse_pixabay_video_url("https://pixabay.com/videos/id-125/"),
            "125",
        )

    def test_reject_non_pixabay_or_non_video_urls(self):
        for url in (
            "http://pixabay.com/videos/id-125/",
            "https://example.com/videos/id-125/",
            "https://pixabay.com/images/id-125/",
            "https://pixabay.com/videos/not-a-numeric-id/",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                pixabay.parse_pixabay_video_url(url)

    def test_exact_id_lookup_is_cached_for_24_hours(self):
        hit = {
            "id": 122230,
            "pageURL": "https://pixabay.com/videos/reading-list-at-library-library-book-122230/",
            "videos": {"medium": {"url": "https://cdn.pixabay.com/video/2020/01/01/122230_medium.mp4"}},
        }
        calls = []
        def opener(request, timeout):
            calls.append(request.full_url)
            return FakeResponse(json.dumps({"hits": [hit]}).encode("utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            first = pixabay.fetch_pixabay_video("122230", "test-key", cache, now=1000, opener=opener)
            second = pixabay.fetch_pixabay_video("122230", "test-key", cache, now=1001, opener=opener)
            self.assertEqual(first["id"], second["id"])
            self.assertEqual(len(calls), 1)
            self.assertIn("id=122230", calls[0])

    def test_download_uses_medium_mp4_and_writes_only_to_requested_temp_path(self):
        hit = {
            "id": 122230,
            "pageURL": "https://pixabay.com/videos/reading-list-at-library-library-book-122230/",
            "user": "PixabayCreator",
            "tags": "library, books",
            "duration": 19,
            "videos": {
                "medium": {"url": "https://cdn.pixabay.com/video/2020/01/01/122230_medium.mp4"},
                "large": {"url": "https://cdn.pixabay.com/video/2020/01/01/122230_large.mp4"},
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "workspace" / "assets" / "clip.mp4"
            result = pixabay.download_pixabay_video(
                hit, output,
                opener=lambda request, timeout: FakeResponse(b"temporary-mp4-bytes", {"Content-Length": "20"}),
            )
            self.assertEqual(output.read_bytes(), b"temporary-mp4-bytes")
            self.assertEqual(result["quality"], "medium")
            self.assertEqual(result["pixabay_id"], "122230")
            self.assertEqual(result["creator"], "PixabayCreator")


if __name__ == "__main__":
    unittest.main()
