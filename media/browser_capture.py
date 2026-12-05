"""Shared Playwright video-recording lifecycle for all scene renderers."""

import tempfile


class BrowserVideoCapture:
    """Own a browser context and recording directory until post-capture encoding ends.

    The caller controls page setup, visual QA and timeline-specific FFmpeg encoding.
    This class only standardizes viewport, recording configuration, context shutdown,
    recording-path retrieval and temporary-file lifetime.
    """

    def __init__(
        self, browser, *, viewport, record_video_size=None,
        device_scale_factor=1, prefix="browser_scene_",
    ):
        self.browser = browser
        self.viewport = dict(viewport or {})
        self.record_video_size = dict(record_video_size or self.viewport)
        self.device_scale_factor = float(device_scale_factor)
        self.prefix = str(prefix or "browser_scene_")
        self.record_dir = None
        self.page = None
        self.video = None
        self.recording_path = None
        self.close_error = None
        self.path_error = None
        self._temporary_directory = None
        self._context = None

    def __enter__(self):
        self._temporary_directory = tempfile.TemporaryDirectory(prefix=self.prefix)
        self.record_dir = self._temporary_directory.name
        try:
            self._context = self.browser.new_context(
                viewport=self.viewport,
                device_scale_factor=self.device_scale_factor,
                record_video_dir=self.record_dir,
                record_video_size=self.record_video_size,
            )
            self.page = self._context.new_page()
            self.video = self.page.video
            return self
        except Exception:
            try:
                if self._context is not None:
                    self._context.close()
            finally:
                self._temporary_directory.cleanup()
                self._temporary_directory = None
            raise

    def close(self, *, suppress_errors=False):
        """Close Chromium first, then resolve its completed recording path."""
        if self._context is not None:
            context, self._context = self._context, None
            try:
                context.close()
            except Exception as error:
                self.close_error = error
        if self.video is not None and self.recording_path is None and self.path_error is None:
            try:
                self.recording_path = self.video.path()
            except Exception as error:
                self.path_error = error
        if not suppress_errors:
            if self.close_error is not None:
                raise self.close_error
            if self.path_error is not None:
                raise self.path_error
        return self.recording_path

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            self.close(suppress_errors=exc_type is not None)
        finally:
            if self._temporary_directory is not None:
                self._temporary_directory.cleanup()
                self._temporary_directory = None
        return False
