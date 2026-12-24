"""Regression tests for production workflow side-effect and publishing contracts."""
import unittest
from pathlib import Path

class WorkflowSafetyContractTests(unittest.TestCase):
    def _read(self, path):
        return Path(path).read_text(encoding="utf-8")


    def test_community_post_publish_workflow_uses_valid_actions_expressions_and_preflights_secrets(self):
        source = self._read(".github/workflows/youtube_community_post_publish_test.yml")
        for expression in (
            "${{ inputs.article_url }}",
            "${{ secrets.OPENROUTER_API_KEY }}",
            "${{ secrets.YT_CLIENT_ID }}",
            "${{ secrets.YT_CLIENT_SECRET }}",
            "${{ secrets.YT_REFRESH_TOKEN }}",
            "${{ github.step_summary }}",
            "${{ github.run_id }}",
        ):
            self.assertIn(expression, source)
        self.assertNotIn("${ inputs.", source)
        self.assertNotIn("${ secrets.", source)
        self.assertNotIn("${ github.", source)
        self.assertLess(
            source.index("Validate required publishing secrets before article processing"),
            source.index("Generate post draft"),
        )
        self.assertIn("actions/cache/restore@v4", source)
        self.assertIn("actions/cache/save@v4", source)
        self.assertIn("run: python publish_community_post.py", source)

    def test_community_post_workflows_separate_draft_history_and_require_publish_confirmation(self):
        publish = self._read(".github/workflows/youtube_community_post_publish_test.yml")
        draft = self._read(".github/workflows/youtube_community_post_draft.yml")
        self.assertIn("confirm_public_publish:", publish)
        self.assertIn("default: false", publish)
        self.assertIn("if: inputs.confirm_public_publish == true", publish)
        self.assertIn("CONFIRM_PUBLIC_PUBLISH: " + "$" + "{{ inputs.confirm_public_publish }}", publish)
        self.assertIn('COMMUNITY_POST_RECORD_HISTORY: "false"', publish)
        self.assertIn("community-post-published-v1-", publish)
        self.assertIn("community_post_published_history.json", publish)
        self.assertIn("community_post_draft_history.json", draft)
        self.assertIn("community-post-draft-history-v1-", draft)
        self.assertNotIn("community_post_history.json", draft)
        self.assertIn('COMMUNITY_POST_RECORD_HISTORY: "true"', draft)

    def test_all_video_workflows_restore_broll_cache_without_implicit_test_saves(self):
        shared_action = self._read(".github/actions/prepare-production-environment/action.yml")
        self.assertIn("uses: actions/cache/restore@v4", shared_action)
        # B-roll history is restored as one entry of the multi-path cache
        # (with the presentation/asset-usage histories), not a lone path.
        self.assertIn("assets/broll_history.json", shared_action)
        self.assertIn("broll-history-v1-", shared_action)
        # Saving moved into the shared persist action, which skips every
        # persistent cache write for test-mode runs; each workflow must
        # forward its test_mode input so test runs never save implicitly.
        persist_action = self._read(".github/actions/persist-production-media/action.yml")
        self.assertIn("uses: actions/cache/save@v4", persist_action)
        self.assertIn("assets/broll_history.json", persist_action)
        self.assertIn(
            "if: " + "$" + "{{ always() && inputs.test-mode != 'true' }}",
            persist_action,
        )
        for path in (".github/workflows/render.yml", ".github/workflows/minimal_story.yml", ".github/workflows/special_topic.yml"):
            source = self._read(path)
            self.assertIn("uses: ./.github/actions/prepare-production-environment", source, path)
            self.assertIn("uses: ./.github/actions/persist-production-media", source, path)
            self.assertIn("test-mode: " + "$" + "{{ inputs.test_mode || 'false' }}", source, path)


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
            if path.endswith("render.yml"):
                # Daily deliberately saves even in test mode: the same cache
                # carries the TTS cache and Azure usage ledger, which must
                # persist across runs for quota discipline (presentation
                # history itself is only written by formal renders).
                self.assertIn("if: " + "$" + "{{ always() }}", source, path)
            else:
                self.assertIn(
                    "if: " + "$" + "{{ always() && inputs.test_mode != true }}",
                    source,
                    path,
                )
            self.assertIn("            history_db", source, path)
            self.assertNotIn("Commit production self-learning history", source, path)
            # The DCA ledger still intentionally rebases its own update; only
            # production-learning history must no longer be committed to Git.
            self.assertLess(
                source.index("Capture final workflow failure diagnostics"),
                source.index("Save cross-run production learning history"),
                path,
            )

    def test_preview_release_requires_success_and_non_test_run(self):
        expected = {
            ".github/workflows/render.yml": ("daily_main.mp4", "daily"),
            ".github/workflows/minimal_story.yml": ("story_main.mp4", "story"),
            ".github/workflows/special_topic.yml": ("tutorial_main.mp4", "tutorial"),
        }
        for path, (filename, pipeline) in expected.items():
            source = self._read(path)
            self.assertIn('id: preview_file', source, path)
            self.assertIn('if [ -f ' + filename + ' ]', source, path)
            self.assertIn("steps.preview_file.outputs.exists == 'true'", source, path)
            self.assertNotIn("hashFiles('" + filename + "')", source, path)
            self.assertIn('id: publish_preview', source, path)
            self.assertIn(f"python3 -m scripts.publish_preview_release {pipeline}", source, path)
            self.assertNotIn("gh release create", source, path)
            self.assertNotIn("FILES=()", source, path)

    def test_shared_preview_release_publisher_preserves_distinct_programme_profiles(self):
        source = self._read("scripts/publish_preview_release.py")
        for required in (
            '"daily":',
            '"story":',
            '"tutorial":',
            '"latest-preview-daily"',
            '"latest-preview-story"',
            '"latest-preview-tutorial"',
            '"daily_slide_layout_audit.jsonl"',
            '"story_scene_preflight.json"',
            '"topic_broll_manifest.json"',
            "upload_release_assets(",
        ):
            self.assertIn(required, source)

    def test_all_production_workflows_use_shared_media_cache_persistence_action(self):
        action = self._read(".github/actions/persist-production-media/action.yml")
        for required in (
            "Save cross-episode B-roll history",
            "Pack and encrypt media asset library",
            "Save encrypted media asset library",
            "broll-history-v1-",
            "media-library-v1-",
            "SKIP_EMPTY_MEDIA_LIBRARY",
            "inputs.asset-library-key",
        ):
            self.assertIn(required, action)
        self.assertIn("inputs.test-mode != 'true'", action)
        for path in (
            ".github/workflows/render.yml",
            ".github/workflows/minimal_story.yml",
            ".github/workflows/special_topic.yml",
        ):
            source = self._read(path)
            self.assertIn("uses: ./.github/actions/persist-production-media", source, path)
            self.assertNotIn("Pack and encrypt media asset library", source, path)
        self.assertIn('skip-empty-media-library: "true"', self._read(".github/workflows/minimal_story.yml"))
        self.assertIn('skip-empty-media-library: "false"', self._read(".github/workflows/render.yml"))
        self.assertIn('skip-empty-media-library: "false"', self._read(".github/workflows/special_topic.yml"))

    def test_shared_production_environment_action_preserves_cache_restore_sequence(self):
        action = self._read(".github/actions/prepare-production-environment/action.yml")
        required_steps = (
            "Prepare persistent B-roll history",
            "Restore latest YouTube audience analytics",
            "Restore cross-run production learning history",
            "Restore cross-episode B-roll history",
            "Prepare media asset library cache",
            "Restore encrypted media asset library",
            "Unlock reusable media assets",
        )
        positions = [action.index(step) for step in required_steps]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("ASSET_LIBRARY_KEY: ${{ inputs.asset-library-key }}", action)
        self.assertNotIn("secrets.ASSET_LIBRARY_KEY", action)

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
            self.assertLess(source.index(safe_step), source.index("Prepare shared production environment"), path)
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
        source = self._read("scripts/publish_preview_release.py")
        for tag in (
            '"latest-preview-daily"',
            '"latest-preview-story"',
            '"latest-preview-tutorial"',
        ):
            self.assertIn(tag, source)

    def test_publish_workflow_requires_pipeline_selection_and_defaults_unlisted(self):
        source = self._read(".github/workflows/publish_youtube.yml")
        self.assertIn("pipeline_type:", source)
        self.assertIn("required: true", source)
        self.assertIn("default: 'unlisted'", source)
        self.assertIn("source_run_position:", source)
        self.assertIn("default: '1'", source)
        self.assertIn("options:", source)
        self.assertIn('daily) WORKFLOW_FILE="render.yml"', source)
        self.assertIn('story) WORKFLOW_FILE="minimal_story.yml"', source)
        self.assertIn('tutorial) WORKFLOW_FILE="special_topic.yml"', source)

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
        self.assertIn("require_publish_ready(qa_report_path, pipeline=pipeline,", publisher)
        self.assertIn("privacy_status=_privacy_status())", publisher)
        uploader = self._read("youtube_uploader.py")
        self.assertIn('"qa_report_path": qa_report_path', uploader)
    def test_ci_runs_when_any_workflow_or_composite_action_changes(self):
        source = self._read(".github/workflows/validate.yml")
        self.assertGreaterEqual(source.count('".github/workflows/**"'), 2)
        self.assertGreaterEqual(source.count('".github/actions/**"'), 2)

    def test_publish_workflow_can_download_a_specific_actions_artifact_without_bypassing_qa(self):
        source = self._read(".github/workflows/publish_youtube.yml")
        self.assertIn("source_run_position:", source)
        self.assertIn("actions: read", source)
        self.assertIn('gh run list --repo "$GH_REPO" --workflow "$WORKFLOW_FILE"', source)
        self.assertIn('gh run download "$SOURCE_RUN_ID"', source)
        self.assertIn('find "$DOWNLOAD_DIR" -type f -name publish_bundle.json', source)
        # Failed production runs may contain a usable preview artifact, but
        # the uploader must still enforce the independent production QA gate.
        self.assertIn("RUN_CONCLUSION", source)
        self.assertNotIn('select(.conclusion == "success")', source)
        self.assertIn("可發布影片候選清單", source)
        publisher = self._read("publish_preview_to_youtube.py")
        self.assertIn("require_publish_ready(qa_report_path, pipeline=pipeline,", publisher)
        self.assertIn("不支援或缺少 pipeline_type", self._read("publish_preview_to_youtube.py"))
        publisher = self._read("publish_preview_to_youtube.py")
        self.assertIn("require_publish_ready(qa_report_path, pipeline=pipeline,", publisher)
        for path in (
            ".github/workflows/render.yml",
            ".github/workflows/minimal_story.yml",
            ".github/workflows/special_topic.yml",
        ):
            source = self._read(path)
            self.assertIn("            publish_bundle.json", source, path)


    def test_publish_picker_skips_legacy_artifacts_without_valid_manifest(self):
        source = self._read(".github/workflows/publish_youtube.yml")
        self.assertIn("FOUND_VALID_BUNDLE", source)
        self.assertIn("缺少 publish_bundle.json", source)
        self.assertIn("略過節目類型不符的 Artifact", source)
        self.assertIn("SELECTED_POSITION=$((SELECTED_POSITION + 1))", source)
        self.assertIn("require_publish_ready(qa_report_path, pipeline=pipeline,", self._read("publish_preview_to_youtube.py"))

if __name__ == "__main__":
    unittest.main()
