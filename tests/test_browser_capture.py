"""Shared Playwright recording lifecycle regression tests."""

import os
import unittest

from media.browser_capture import BrowserVideoCapture


class _FakeVideo:
    def __init__(self, context, record_dir):
        self.context = context
        self.record_dir = record_dir

    def path(self):
        if not self.context.closed:
            raise AssertionError("video.path() must be read after context.close()")
        path = os.path.join(self.record_dir, "scene.webm")
        with open(path, "wb") as handle:
            handle.write(b"recording")
        return path


class _FakePage:
    def __init__(self, context, record_dir):
        self.video = _FakeVideo(context, record_dir)


class _FakeContext:
    def __init__(self, options):
        self.options = options
        self.closed = False

    def new_page(self):
        return _FakePage(self, self.options["record_video_dir"])

    def close(self):
        self.closed = True


class _FakeBrowser:
    def __init__(self):
        self.context = None

    def new_context(self, **options):
        self.context = _FakeContext(options)
        return self.context


class BrowserVideoCaptureTests(unittest.TestCase):
    def test_shared_capture_closes_context_before_resolving_recording_path(self):
        browser = _FakeBrowser()
        with BrowserVideoCapture(
            browser,
            viewport={"width": 1920, "height": 1080},
            record_video_size={"width": 1920, "height": 1080},
            device_scale_factor=2,
            prefix="test_scene_",
        ) as capture:
            record_dir = capture.record_dir
            self.assertTrue(os.path.isdir(record_dir))
            self.assertEqual(browser.context.options["device_scale_factor"], 2)
            recording_path = capture.close()
            self.assertTrue(browser.context.closed)
            self.assertTrue(os.path.isfile(recording_path))
            self.assertEqual(capture.recording_path, recording_path)

        self.assertFalse(os.path.exists(record_dir))

    def test_context_manager_closes_and_resolves_recording_when_caller_does_not(self):
        browser = _FakeBrowser()
        with BrowserVideoCapture(
            browser, viewport={"width": 64, "height": 64}, prefix="auto_close_"
        ) as capture:
            record_dir = capture.record_dir
        self.assertTrue(browser.context.closed)
        self.assertTrue(capture.recording_path.endswith("scene.webm"))
        self.assertFalse(os.path.exists(record_dir))


if __name__ == "__main__":
    unittest.main()
