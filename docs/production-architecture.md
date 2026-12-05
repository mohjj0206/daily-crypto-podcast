# Production architecture contract

## Purpose

Daily, Mini Story, Special Topic and Tutorial are editorial formats, not separate media-production engines. They may choose different source material, narration, slide/story layouts, aspect ratios and Shorts editorial strategies, but every shared production concern must have one implementation in `media/production_core.py`.

## Canonical execution flow

1. The programme entry point creates exactly one `ProductionCore` for the episode.
2. The main renderer calls `begin_episode()` once. This resets the episode-scoped B-roll rotation, scene cache, validation cache and output registry.
3. Every rendered output opens a named B-roll scope with `begin_broll_output("main" | "short")`.
4. All narration uses `synthesize_segments()` or `synthesize_grouped_segments()`; both delegate to the same bounded TTS service and preserve global ordering.
5. All narration timing records use `NarrationTimeline` and `append_narration_segment()`. Programme-specific code may map its editorial units (slides/pages) onto that clock, but must not invent a second clock or infer durations from character counts after TTS.
6. All B-roll requests use `resolve_scene_asset()`. Renderers must not call B-roll engine search, ledger, audit or statistics APIs directly.
7. Each output writes its scoped report with `write_broll_output_report()`. The episode entry point writes the aggregate with `write_broll_episode_report()` and its sidecar with `write_broll_audit_report()`.
8. Main narrated outputs use `finalize_narrated_output()`. Every final media file uses `validate_output()`. Optional Shorts use `render_optional_output()` so a Shorts failure cannot invalidate a successfully rendered main video.
9. Daily, Mini Story, Special Topic and Tutorial mascot reactions use `ProductionCore.schedule_reactions()`; the same policy builds the intervals and persists each output's reaction report. Programme-specific dialogue and subtitle events remain inputs, not duplicated reaction engines.
10. Daily, Mini Story, Special Topic and Tutorial route post-render visual/editorial QA through `ProductionCore.audit_outputs()`; the core registers the same ffprobe acceptance in its output registry so downstream consumers use one authoritative record.

## Shared responsibilities (one implementation only)

- Episode lifecycle and output registration.
- Playwright recording-context ownership, temporary recording-directory lifetime and completed recording-path retrieval through `media/browser_capture.py`.
- TTS worker-pool execution, ordering and grouped/flat batching.
- Narration clock records and media-duration acceptance.
- B-roll search dispatch, scene cache, asset validation, episode rotation, per-output statistics and episode inventory.
- Versioned output/episode reports and B-roll audit sidecars.
- Main narrated-output audio mix, host/reaction composition, reaction scheduling/reporting for Daily, Mini Story, Special Topic and Tutorial outputs, integrity report and final validation.
- Optional-output failure isolation.
- Main → optional Shorts upload orchestration, including independent Shorts failure handling.

## Programme-specific responsibilities (configuration/data only)

- Source research, script generation and editorial completeness.
- Daily market brief versus Mini Story source-led narrative.
- Slide/page planning, visual composition, HTML/CSS, aspect ratio and motion design.
- Programme-specific subtitle wording/layout and Shorts editorial selection.
- Branding, titles, descriptions and publishing metadata.

Programme-specific code may supply callbacks, paths, timing inputs, layout data and labels to the shared core. It must not fork the shared implementation.

## Non-negotiable regression rules

- Daily Main, Daily Shorts, Mini Story Main, Mini Story Shorts, Special Topic Main, Tutorial Main and Tutorial Shorts must all use the named output-scope API.
- No renderer/orchestrator may call `broll_engine.reset_episode_rotation()`, `get_episode_manifest()`, `get_episode_audit()`, `get_episode_stats()`, `get_episode_audit_summary()` or the private API-key accessor.
- No pipeline may hand-assemble an episode-wide B-roll report or audit sidecar. Special Topic uses the same named `main` scope, output manifest, episode aggregate and audit sidecar as the other pipelines.
- Main and Shorts reports remain independently scoped; the episode report includes all successful outputs, including Special Topic and Tutorial.
- A change to a shared concern must be implemented and tested in `ProductionCore`, not separately in Daily and Mini Story.
- Keep programme-specific visual/editorial differences intentional. Do not force identical slide design or Shorts content merely to claim shared architecture.

## Verification

The architecture contract is enforced by `tests/test_production_core.py`, `tests/test_broll_policy.py` and `tests/test_video_pipeline_contracts.py`. A green syntax-only workflow is necessary but not sufficient: the full unit/regression suite and a safe test-mode render for each programme are required before declaring the migration production-verified.


## ProductionPlan coverage

All four editorial entrypoints now call `ProductionCore.begin_episode(plan=...)`
with the same neutral plan contract. Each programme supplies a dedicated
adapter from its existing input shape; no workflow inputs or editorial schemas
are merged. The plan is the common execution/telemetry boundary, not a shared
story generator or a forced common slide design.


Special Topic dialogue synthesis is now orchestrated by
`ProductionCore.synthesize_segments()`. Its Neural2/Wavenet profile,
1.2 speaking rate, text normalization and pronunciation rules remain
programme-specific; only the shared TTS stage lifecycle and timing are
centralized.


All four main-video programmes route rendered scene files through
`ProductionCore.render_scene()`. The common boundary validates scene identity,
stage telemetry and non-empty output while programme-specific visual rendering
remains separate.


The main-video segment assembly boundary is now used by all four programmes.
Special Topic and Tutorial pass their existing ordered intro/scene/outro
segments to `assemble_episode_segments()`; no scene timing or encoding policy
is changed. Tutorial Shorts now use the shared `finalize_short_output()`
path with the same portrait dimensions, silent brand outro and validation
tolerance as before. The programme-specific outro filename prevents
cross-programme artifact collisions.


All four main-video entrypoints now converge on
`ProductionCore.finalize_narrated_output()`. The shared method owns the
finalization stage lifecycle, reaction report scheduling, media validation and
content-integrity update. Programme-specific mix and avatar-composition
functions are injected as callbacks. Special Topic copies its already
concatenated narration soundtrack unchanged into the finalizer input; Tutorial
continues to use its existing bed-mix and lesson avatar compositor.


Special Topic publishing now uses the common `youtube_uploader` lifecycle.
The shared uploader accepts programme-specific privacy, engagement and
playlist options so Special Topic preserves its existing unlisted-only upload
policy without adding comments or playlist insertion. Metadata, upload
confirmation and thumbnail handling are centralized; chapter generation,
description content, tags and B-roll attribution remain programme-owned.


Optional Shorts rendering and its final validation are now handled by one
`ProductionCore.render_optional_output()` boundary across Daily, Mini Story
and Tutorial. The helper accepts programme-specific validation callbacks and
cleanup paths. A render or validation failure removes only partial Shorts
artifacts and returns no Shorts result; it never rolls back a valid main video.


All three production workflows now share the same composite environment-preparation action for persistent analytics, production-learning, B-roll and encrypted asset-library caches. Tutorial-specific model caches, execution inputs, progress commits and preview-release behavior remain in its workflow.


Post-render B-roll and encrypted media-library persistence now share one
composite action across the production workflows. Cache keys and TEST_MODE
gating are centralized, while Mini Story's empty-library protection remains
an explicit input. Production-learning cache persistence stays in its
existing post-diagnostics position.


Tutorial main and optional Shorts uploads now use the shared
`upload_episode_outputs()` lifecycle. Programme-specific descriptions, tags,
asset labels and the evergreen playlist remain configuration; shared code owns
upload confirmation, thumbnail handling, portrait validation and Shorts
failure isolation.


GitHub Release preview publication now uses one shared script for Daily, Mini
Story and Tutorial. Programme-specific release tags, titles and artifact
allowlists remain explicit profiles; the shared layer owns release lookup,
creation, and bounded asset upload. Existing workflow success/TEST_MODE gates
and Daily legacy output-name normalization are preserved.


The manual Release-preview publisher also delegates main video, thumbnail,
optional Shorts, playlist and caller-provided first-comment actions to the
shared YouTube episode orchestrator. Its QA preflight, bundle metadata and
selected privacy status remain unchanged; optional Shorts failure does not
invalidate a successful main upload.


Narration-audio concatenation is now coordinated by
`ProductionCore.assemble_audio_segments()` across Daily, Mini Story, Special
Topic and Tutorial. The helper preserves programme-specific manifest path
conventions, segment ordering and existing FFmpeg audio encoding choices.
Daily Shorts keeps its lossless PCM concat path while sharing manifest
creation, input/output checks and telemetry with the other pipelines.
