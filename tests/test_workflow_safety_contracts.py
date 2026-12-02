"""Regression tests for production workflow side-effect and publishing contracts."""
import unittest
from pathlib import Path

class WorkflowSafetyContractTests(unittest.TestCase):
    def _read(self, path):
        return Path(path).read_text(encoding="utf-8")

    def test_all_video_workflows_restore_broll_cache_without_implicit_test_saves(self):
        for path in (".github/workflows/render.yml", ".github/workflows/minimal_story.yml", ".github/workflows/special_topic.yml"):
            source = self._read(path)
            self.assertIn("uses: actions/cache/restore@v4", source, path)
            self.assertIn("uses: actions/cache/save@v4", source, path)
            self.assertIn("if: " + "$" + "{{ always() && inputs.test_mode != true }}", source, path)


    def test_all_production_workflows_persist_adaptive_broll_learning_after_diagnostics(self):
        for path in (
            ".github/workflows/render.yml",
            ".github/workflows/minimal_story.yml",
            ".github/workflows/special_topic.yml",
        ):
            source = self._read(path)
            self.assertIn("assets/broll_learning_policy.json", source, path)
            self.assertIn("assets/production_learning_history.json", source, path)
            self.assertIn("production_stage_timings.jsonl", source, path)
            self.assertIn(
                "if: " + "$" + "{{ always() && inputs.test_mode != true }}",
                source,
                path,
            )
            self.assertLess(
                source.index("Capture final workflow failure diagnostics"),
                source.index("Commit production self-learning history"),
                path,
            )
            self.assertLess(
                source.index("Commit production self-learning history"),
                source.index("Save cross-run production learning history"),
                path,
            )

    def test_preview_release_requires_success_and_non_test_run(self):
        expected_files = {".github/workflows/render.yml":"daily_main.mp4", ".github/workflows/minimal_story.yml":"story_main.mp4", ".github/workflows/special_topic.yml":"tutorial_main.mp4"}
        for path, filename in expected_files.items():
            source = self._read(path)
            expected = "if: " + "$" + "{{ success() && inputs.test_mode != true && hashFiles('" + filename + "') != '' }}"
            self.assertIn(expected, source, path)
            self.assertIn('id: publish_preview', source, path)
            self.assertIn('python3 -m scripts.github_release_upload "${PREVIEW_TAG}" "${FILES[@]}"', source, path)

    def test_containerized_workflows_configure_git_safe_directory_and_explicit_gh_repo(self):
        for path in (
            ".github/workflows/render.yml",
            ".github/workflows/minimal_story.yml",
            ".github/workflows/special_topic.yml",
        ):
            source = self._read(path)
            safe_step = "Configure Git safe directory for container workspace"
            self.assertIn(safe_step, source, path)
            self.assertIn('git config --global --add safe.directory "$GITHUB_WORKSPACE"', source, path)
            self.assertLess(source.index(safe_step), source.index("Prepare persistent B-roll history"), path)
            self.assertIn("GH_REPO: " + "$" + "{{ github.repository }}", source, path)

        publisher = self._read(".github/workflows/publish_youtube.yml")
        self.assertIn("GH_REPO: " + "$" + "{{ github.repository }}", publisher)

    def test_daily_dca_ledger_commit_survives_non_core_preview_failure_but_requires_successful_build(self):
        source = self._read(".github/workflows/render.yml")
        self.assertIn(
            "if: " + "$" + "{{ always() && steps.build_video.outcome == 'success' && inputs.test_mode != true && (github.event_name != 'workflow_dispatch' || inputs.enable_youtube_upload == true) }}",
            source,
        )

    def test_each_pipeline_uses_a_separate_preview_release(self):
        expected_tags = {".github/workflows/render.yml":'PREVIEW_TAG="latest-preview-daily"', ".github/workflows/minimal_story.yml":'PREVIEW_TAG="latest-preview-story"', ".github/workflows/special_topic.yml":'PREVIEW_TAG="latest-preview-tutorial"'}
        for path, tag in expected_tags.items():
            self.assertIn(tag, self._read(path), path)

    def test_publish_workflow_requires_pipeline_selection_and_defaults_unlisted(self):
        source = self._read(".github/workflows/publish_youtube.yml")
        self.assertIn("pipeline_type:", source)
        self.assertIn("required: true", source)
        self.assertIn("default: 'unlisted'", source)
        self.assertIn('daily) PREVIEW_TAG="latest-preview-daily"', source)
        self.assertIn('story) PREVIEW_TAG="latest-preview-story"', source)
        self.assertIn('tutorial) PREVIEW_TAG="latest-preview-tutorial"', source)

    def test_each_production_workflow_serializes_same_pipeline_runs(self):
        expected = {
            ".github/workflows/render.yml": "video-production-${{ github.ref }}",
            ".github/workflows/minimal_story.yml": "video-production-${{ github.ref }}",
            ".github/workflows/special_topic.yml": "video-production-${{ github.ref }}",
            ".github/workflows/publish_youtube.yml": "youtube-publish-${{ github.ref }}",
        }
        for path, group in expected.items():
            source = self._read(path)
            self.assertIn("concurrency:", source, path)
            self.assertIn(group, source, path)
            self.assertIn("cancel-in-progress: false", source, path)

    def test_every_preview_release_carries_the_shared_production_qa_report(self):
        for path in (".github/workflows/render.yml", ".github/workflows/minimal_story.yml", ".github/workflows/special_topic.yml"):
            source = self._read(path)
            self.assertIn("production_qa_report.json", source, path)
        publisher = self._read("publish_preview_to_youtube.py")
        self.assertIn("require_publish_ready(qa_report_path, pipeline=pipeline)", publisher)
        uploader = self._read("youtube_uploader.py")
        self.assertIn('"qa_report_path": qa_report_path', uploader)
    def test_ci_runs_when_any_workflow_or_composite_action_changes(self):
        source = self._read(".github/workflows/validate.yml")
        self.assertGreaterEqual(source.count('".github/workflows/**"'), 2)
        self.assertGreaterEqual(source.count('".github/actions/**"'), 2)

    def test_publish_workflow_can_download_a_specific_actions_artifact_without_bypassing_qa(self):
        source = self._read(".github/workflows/publish_youtube.yml")
        self.assertIn("source_run_id:", source)
        self.assertIn("source_artifact_name:", source)
        self.assertIn("actions: read", source)
        self.assertIn('gh run download "$SOURCE_RUN_ID"', source)
        self.assertIn('find "$DOWNLOAD_DIR" -type f -name publish_bundle.json', source)
        self.assertIn("不支援或缺少 pipeline_type", self._read("publish_preview_to_youtube.py"))
        publisher = self._read("publish_preview_to_youtube.py")
        self.assertIn("require_publish_ready(qa_report_path, pipeline=pipeline)", publisher)
        for path in (
            ".github/workflows/render.yml",
            ".github/workflows/minimal_story.yml",
            ".github/workflows/special_topic.yml",
        ):
            source = self._read(path)
            self.assertIn("            publish_bundle.json", source, path)


    def test_publish_workflow_has_recent_video_picker_and_keeps_manual_override_optional(self):
        source = self._read(".github/workflows/publish_youtube.yml")
        selector = self._read("scripts/select_publish_artifact.py")
        self.assertIn("video_slot:", source)
        self.assertIn("type: choice", source)
        self.assertIn("VIDEO_SLOT: " + "$" + "{{ inputs.video_slot }}", source)
        self.assertIn("scripts/select_publish_artifact.py", source)
        self.assertIn("--slot", source)
        self.assertIn("source_run_id:", source)
        self.assertIn('run.get("head_branch") != "main"', selector)
        self.assertIn('run.get("conclusion") != "success"', selector)
        self.assertIn('not item.get("expired", False)', selector)
        self.assertIn("publish_bundle.json", source)
        self.assertIn("while [ \"$CURRENT_SLOT\" -le 10 ]", source)
        self.assertIn("略過舊版 Artifact", source)
        self.assertIn("FOUND_BUNDLE", source)
        self.assertIn("require_publish_ready(qa_report_path, pipeline=pipeline)", self._read("publish_preview_to_youtube.py"))

if __name__ == "__main__":
    unittest.main()
