import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.publish_preview_release import publish_preview_release


class PublishPreviewReleaseTests(unittest.TestCase):
    def _runner(self, calls, *, existing=False):
        def run(command, **kwargs):
            calls.append((command, kwargs))
            if command[:3] == ["gh", "release", "view"]:
                code = 0 if existing else 1
                return subprocess.CompletedProcess(command, code, "", "not found" if code else "")
            return subprocess.CompletedProcess(command, 0, "created", "")
        return run

    def _env(self):
        return {
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": "mohjj0206/daily-crypto-podcast",
            "GITHUB_RUN_ID": "123456",
            "GITHUB_SHA": "abc123",
        }

    def test_daily_release_normalizes_legacy_names_and_uploads_allowlisted_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in (
                "output.mp4", "short.mp4", "thumb.jpg", "transcript.txt",
                "publish_bundle.json", "daily_broll_manifest.json",
                "unrelated-secret.txt",
            ):
                (root / name).write_text(name, encoding="utf-8")
            calls = []
            uploader = mock.Mock(return_value=0)

            result = publish_preview_release(
                "daily",
                root=root,
                env=self._env(),
                runner=self._runner(calls),
                uploader=uploader,
            )

            self.assertEqual(result, 0)
            self.assertTrue((root / "daily_main.mp4").is_file())
            self.assertTrue((root / "daily_short.mp4").is_file())
            self.assertTrue((root / "daily_thumb.jpg").is_file())
            tag, assets = uploader.call_args.args
            self.assertEqual(tag, "latest-preview-daily")
            self.assertEqual(
                [Path(asset).name for asset in assets],
                [
                    "daily_main.mp4", "daily_short.mp4", "daily_thumb.jpg",
                    "transcript.txt", "publish_bundle.json", "daily_broll_manifest.json",
                ],
            )
            self.assertNotIn("unrelated-secret.txt", [Path(asset).name for asset in assets])
            create = calls[1][0]
            self.assertEqual(create[:4], ["gh", "release", "create", "latest-preview-daily"])
            self.assertIn("每日晨報 Preview", create)
            notes = create[create.index("--notes") + 1]
            self.assertIn("Pipeline: daily\nRun: https://github.com/mohjj0206/daily-crypto-podcast/actions/runs/123456\nCommit: abc123", notes)
            self.assertNotIn("\\n", notes)

    def test_story_and_tutorial_keep_separate_release_profiles(self):
        cases = (
            ("story", "story_main.mp4", "story_short.mp4", "latest-preview-story"),
            ("tutorial", "tutorial_main.mp4", "tutorial_short.mp4", "latest-preview-tutorial"),
        )
        for pipeline, main_name, short_name, tag in cases:
            with self.subTest(pipeline=pipeline), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / main_name).write_text("main", encoding="utf-8")
                (root / short_name).write_text("short", encoding="utf-8")
                calls = []
                uploader = mock.Mock(return_value=0)
                result = publish_preview_release(
                    pipeline,
                    root=root,
                    env=self._env(),
                    runner=self._runner(calls, existing=True),
                    uploader=uploader,
                )
                self.assertEqual(result, 0)
                self.assertEqual(uploader.call_args.args[0], tag)
                self.assertEqual(
                    [Path(asset).name for asset in uploader.call_args.args[1]],
                    [main_name, short_name],
                )
                # An existing Release is no longer left stale: its notes are
                # refreshed to the current run before assets are uploaded.
                self.assertEqual(len(calls), 2)
                edit = calls[1][0]
                self.assertEqual(edit[:4], ["gh", "release", "edit", tag])
                notes = edit[edit.index("--notes") + 1]
                self.assertIn("actions/runs/123456", notes)
                self.assertNotIn("\\n", notes)

    def test_missing_required_main_skips_release_creation_and_upload(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            uploader = mock.Mock(return_value=0)
            result = publish_preview_release(
                "story",
                root=directory,
                env=self._env(),
                runner=self._runner(calls),
                uploader=uploader,
            )
        self.assertEqual(result, 0)
        self.assertEqual(calls, [])
        uploader.assert_not_called()

    def test_upload_failure_is_returned_to_fail_the_workflow_step(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "tutorial_main.mp4").write_text("main", encoding="utf-8")
            calls = []
            result = publish_preview_release(
                "tutorial",
                root=directory,
                env=self._env(),
                runner=self._runner(calls, existing=True),
                uploader=mock.Mock(return_value=1),
            )
        self.assertEqual(result, 1)

    def test_unknown_pipeline_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported preview pipeline"):
            publish_preview_release("special_topic")


if __name__ == "__main__":
    unittest.main()
