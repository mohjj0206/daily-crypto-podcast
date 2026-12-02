import contextlib
import io
import subprocess
import unittest

from scripts.github_release_upload import upload_release_assets


class GitHubReleaseUploadTests(unittest.TestCase):
    def test_retries_only_the_asset_that_receives_a_transient_500(self):
        responses = [
            subprocess.CompletedProcess([], 1, "", "HTTP 500 (GitHub Releases API)"),
            subprocess.CompletedProcess([], 0, "uploaded main.mp4", ""),
            subprocess.CompletedProcess([], 0, "uploaded thumb.jpg", ""),
        ]
        calls = []
        delays = []

        def runner(command, **kwargs):
            calls.append(command)
            return responses.pop(0)

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            result = upload_release_assets(
                "latest-preview-daily",
                ["daily_main.mp4", "daily_thumb.jpg"],
                runner=runner,
                sleeper=delays.append,
            )

        self.assertEqual(result, 0)
        self.assertEqual(delays, [5])
        self.assertEqual([call[-2] for call in calls], [
            "daily_main.mp4", "daily_main.mp4", "daily_thumb.jpg"
        ])

    def test_does_not_retry_non_transient_permission_errors(self):
        calls = []
        delays = []

        def runner(command, **kwargs):
            calls.append(command)
            return subprocess.CompletedProcess(command, 1, "", "HTTP 403 (Forbidden)")

        with contextlib.redirect_stderr(io.StringIO()):
            result = upload_release_assets(
                "latest-preview-story",
                ["story_main.mp4"],
                runner=runner,
                sleeper=delays.append,
            )

        self.assertEqual(result, 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(delays, [])

    def test_stops_after_bounded_transient_retries(self):
        calls = []
        delays = []

        def runner(command, **kwargs):
            calls.append(command)
            return subprocess.CompletedProcess(command, 1, "", "HTTP 503 (Service Unavailable)")

        with contextlib.redirect_stderr(io.StringIO()):
            result = upload_release_assets(
                "latest-preview-tutorial",
                ["tutorial_main.mp4"],
                max_attempts=3,
                runner=runner,
                sleeper=delays.append,
            )

        self.assertEqual(result, 1)
        self.assertEqual(len(calls), 3)
        self.assertEqual(delays, [5, 10])


if __name__ == "__main__":
    unittest.main()
