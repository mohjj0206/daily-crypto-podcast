# Video Production Architecture

## Goal

All program formats use one production core. A program may choose its editorial structure, aspect ratio, duration, and visual theme, but must not reimplement shared media operations.

## Current entry points

| Program | Entry point | Main output | Short output |
|---|---|---|---|
| Daily podcast | `build_and_upload.py` → `media_engine.render_main_video` | Daily 16:9 | `media_engine.render_short_video` |
| Minimal Story | `build_minimal_story.py` | `story_main.mp4` | `story_short.mp4` |
| Special Topic | `build_special_topic.py` | `output_topic.mp4` | Topic short path |
| Evergreen Tutorial | `build_special_topic.py` → `media_engine.render_tutorial_episode` | `tutorial_main.mp4` | `tutorial_short.mp4` |

## Shorts portrait-output contract

- Every Shorts export is a dedicated 1080×1920 (9:16) portrait composition. Landscape main-video files are never reused as Shorts exports.
- Daily, Minimal Story and Tutorial Shorts validate the final MP4 dimensions after all overlays, avatar composition and outro concatenation; checking only the browser viewport or intermediate render is insufficient.
- Shared FFprobe validation rejects a Shorts file whose final video stream is not exactly 1080×1920. Both direct YouTube upload and Release-preview publishing repeat this guard before upload.
- Minimal Story does not fall back to horizontal B-roll for portrait scenes. If no relevant vertical footage is available, it uses its native animated background rather than cropping a landscape clip into a portrait frame.
- Portrait failures skip the optional Shorts upload without invalidating a successfully rendered landscape main episode.
- All Shorts captions use one shared baseline at 78% of frame height (about y=1498 on 1080×1920), above the lower platform-control overlay zone. Daily, Mini Story and Tutorial persist the chosen safe-area baseline in their B-roll/QA manifests.
- Daily Shorts reserves the caption band by constraining its active editorial card to the upper-middle area; captions no longer sit on the bottom-most 18 pixels of the encoded frame.

## Shared-core contract

The following capabilities belong to shared modules. Program entry points may pass configuration and copy, but should not duplicate the implementation:

- Branding: intro/outro frame layout, encoding, fade timing, channel copy and avatar placement (`media/branding.py`).
- Audio: TTS segment generation, outro audio, narration/music mixing and silence handling (`media/tts.py`, `media/audio.py`).
- Timeline: narration offsets, slide anchors, reveal events and duration validation (`media/timeline.py`).
- Subtitles: ASS formatting, text normalization, wrapping and timed reveal (`media/subtitles.py`, `media/story_subtitles.py`, `media/broadcast_subtitles.py`).
- Hosts: reusable host assets and speaker-state compositing (`media/avatars.py`, `media/avatar_compositor.py`).
- B-roll: retrieval engine and encrypted reuse pool (`broll_engine.py`, `media_asset_library.py`); request validation, fallback handoff, normalized manifests and attribution (`media/broll_policy.py`).
- Output validation and concatenation (`media/ffmpeg_utils.py`).

A format-specific renderer should be limited to composing its editorial layout from these services.

## Shared browser scene-capture lifecycle

Daily, Mini Story and Tutorial now use `media/browser_capture.py` for the common
Playwright recording lifecycle: viewport and recording configuration,
temporary recording-directory ownership, Chromium context shutdown, and
completed recording-path retrieval. Each renderer still owns its editorial
layout audit, animation clock and encoding policy.

This keeps Daily's poster-plus-animated-tail timing and Mini Story's
frame-count-exact retiming separate where their timeline requirements differ,
without duplicating the fragile browser recording setup/cleanup sequence.

## Daily / Mini Story shared execution contract

The two content entry points normalize their editorial material into
`media/production_plan.py` before starting media production:

- Daily maps its market-script slides and dialogue into a `ProductionPlan`.
- Mini Story maps its research-derived pages and page dialogue into the same
  `ProductionPlan` shape.
- `ProductionCore.begin_episode(plan=...)` validates pipeline identity,
  aspect ratio, unique scene IDs, speaker roles and scene orientation before
  any scene assets are produced. Programme-specific content and visual templates
  remain outside this contract.

Portrait Shorts finalization is centralized in `media/short_output.py`.
Daily and Mini Story still choose their own story beats, page selection, HTML
composition, B-roll queries and subtitle events, but both now use the same
narration-duration gate, audio normalization, silent branded outro assembly,
final FFprobe validation and 9:16 dimension validation.

This is an intentional boundary: shared media execution and acceptance logic
must be common, while editorial selection and visual composition remain
programme-specific. Main-scene browser capture is still implemented by the
Daily slide renderer and Mini Story story capture adapter; it is not yet a
single renderer and must not be described as fully unified.

## Migration status

### Completed in this change

- `media/branding.py` now accepts program-specific outro copy, avatar placement, colors, panel geometry, and dimensions while retaining a single frame drawing implementation.
- Special Topic delegates its outro frame and outro video rendering to the shared branding module. Its distinctive 16:9 topic copy and two lower call-to-action panels remain configuration, not a second renderer.
- Regression tests guard against reintroducing local outro drawing/encoding in Special Topic.
- Daily main, Special Topic, and Tutorial use the same intro audio preparation and video encoding services.
- Daily main, Minimal Story main, Tutorial main, and Minimal Story Shorts use the shared landscape/vertical host compositor in `media/avatar_compositor.py`.
- All landscape and portrait outputs reserve a physically isolated bottom 20% footer: the source visual and slide content are restricted to the upper 80%, the footer is rebuilt as a solid dark band, then subtitles and cat/dog host portraits are composited only inside that band. Daily Shorts and Tutorial Shorts keep their HTML hosts inside the footer and restrict B-roll/cards to the upper 80%. Slide renderers run pre-capture layout fitting and overflow checks; dense content first uses compact spacing and readable font reduction, and must not be silently cropped into the footer. Long captions are width-wrapped and reduced to a safe line count rather than allowed to spill into slide/video content.
- Speaker interval creation, contiguous interval merging, FFmpeg enable expressions, and Short timeline rebasing are centralized in `media/timeline.py`.
- Daily main/Shorts, Minimal Story main/Shorts, Special Topic, and Tutorial main/Shorts now use `NarrationTimeline` for spoken segment starts/ends, subtitle timing, host animation timing, page/card offsets, and slide anchors; format-specific layout consumes the shared clock rather than maintaining independent elapsed counters.
- Finalization: shared concat, FFmpeg audio/video mux, and ffprobe output verification (`media/ffmpeg_utils.py`); voice/music mixing (`media/audio.py`).
- Daily, Minimal Story, Special Topic, and Tutorial now use shared output validation; common concat and final mux helpers are used where a program does not require a custom multi-layer filter graph.
- `tests/test_video_pipeline_contracts.py` guards the cross-entry-point architecture and performs a real one-second FFmpeg smoke render for shared A/V muxing and dual-host compositing when FFmpeg is available.
- Daily, Minimal Story, Special Topic, Tutorial main and Shorts now request reels through `media/broll_policy.fetch_broll_reel()`; layout-specific fallback presentation remains in each renderer.
- Daily, Minimal Story, Special Topic, and Tutorial use the same versioned B-roll report schema and attribution formatter from `media/broll_policy.py`.

### Remaining migration work

1. Special Topic's custom slide capture and multi-layer FFmpeg composition remain programme-specific; only its shared browser capture mechanics should be extracted if a safe compatible boundary is identified.
2. Run TEST_MODE renders for representative Daily, Minimal Story, Special Topic, and Tutorial MP4s; inspect slide/narration sync, host placement, B-roll motion, intro/outro, and audio transitions before removing compatibility wrappers.

## Versioned storyboard contract

`media/storyboard.py` defines the shared, versioned scene schema (`schema_version=2`). Each scene can carry:

- `visual_type`: `broll`, `photo`, `chart`, `infographic`, or `native`; vector and illustration are disabled.
- `visual_query` and `visual_prompt`: topic-specific retrieval terms and composition intent.
- `motion`: a constrained camera-motion instruction, with safe fallback to `slow_zoom_in`.
- `composition`: `side_panel`, `full_bleed`, `split_panel`, `chart_support`, or `none`; defaults are derived safely from visual type.
- `overlay_text` and `emphasis_words`: concise on-screen emphasis metadata.
- `transition`: scene transition intent.

The Daily editorial brief now requests these fields as part of its `slide_plan`; `script_writer.py` validates and normalizes them before caching the generated script. The Daily main renderer uses `visual_query` for retrieval, uses photo-only fallback when the video search has no relevant result, passes each scene's camera-motion instruction to FFmpeg `zoompan`, and avoids placing generic B-roll over a selected chart/native data visual. Visual intent is also written to `main_broll_manifest.json` for audit.

The schema is deliberately additive: legacy cached scripts without these fields continue to render using the existing topic-query fallback. The storyboard metadata does not override the narration clock or invent data. Other program formats can adopt the same schema incrementally while retaining their own visual layouts and pacing.
## Editorial visual composition

`media/visual_composition.py` provides one shared, safe HTML panel builder and responsive panel styling. Relevant photos can be rendered as framed side panels instead of being flattened into full-screen backgrounds. Each panel includes a controlled crop, subtle motion, a concise visual caption, and an escaped media-type label.

- Daily Main uses side panels for eligible real-photo scenes while retaining full-bleed footage when explicitly selected; chart and head-to-head layouts keep their existing focal hierarchy. Vector and illustration stock-search fallbacks are disabled.
- Minimal Story uses the same side-panel component alongside its timed insights and metrics; chart pages retain their native chart.
- Tutorial Main uses the same panel component for concept and process cards; comparison and chart cards retain their dedicated layouts.
- Special Topic reserves a right-side visual area on non-chart cards and overlays the matching visual clip there; chart cards keep their chart-first composition.
- The composition decision and visual type are written to the per-format visual QA manifests.

The panel is optional: missing assets leave the existing native layout intact. It does not create a new narration clock or change TTS segment timing.
 
## Cross-format storyboard adoption

The same schema is now consumed by the major format renderers without forcing their layouts into one template:

- Daily Main: the editorial brief emits scene-level visual type/query/prompt/motion; the renderer selects video or image assets and protects native chart visuals.
- Daily Shorts: the full-frame visual request is normalized through the shared contract and its type/motion is written to the Shorts manifest.
- Minimal Story Main: each spoken page is normalized, uses scene-specific image preferences and camera motion, and records overlay/emphasis intent in its manifest and slide HTML.
- Special Topic: each narration-anchored slide is normalized; chart slides retain their native chart as the focal visual, while non-chart slides can use topic-matched B-roll and the same motion contract.
- Tutorial Main and Shorts: card layout informs the default visual type (chart or photo/B-roll); the short pipeline uses the same schema and image/motion preferences.

Mini Story and Tutorial card HTML now render safe, escaped overlay callouts and emphasis chips. These are actual visual elements, not only manifest metadata. Scene timing remains driven by the existing TTS/NarrationTimeline clocks; the storyboard does not create a second timing source.
## Production core consolidation (Phase 1–4)

### Phase 1 — workflow and release safety

- Daily, Mini Story, Evergreen/Special Topic and YouTube publishing use non-cancelling concurrency groups to prevent competing runs from overwriting programme preview releases or racing the channel publish sequence.
- `TEST_MODE` remains the single safety override for uploads and persistent production side effects. Preview Release updates, history writes and ledger changes are gated separately from temporary Actions artifacts.
- The YouTube preview publisher uses the same `media.ffmpeg_utils.verify_media_output()` implementation as render-time validation. Optional Shorts are only required when Shorts upload is enabled.

### Phase 2 — shared TTS, branding, subtitles and publishing

- `media/tts.py` owns Google Cloud TTS requests, SSML/plain-text byte-safe chunking, voice fallback, audio assembly and duration probing. All six programme render paths now use `synthesize_segments()` for the shared worker pool, stable segment ordering, result-shape checks and positive finite duration validation. Programme-specific voice profiles remain callbacks/configuration, not duplicated TTS implementations.
- `media/branding.py` remains the single intro/outro frame and video implementation; programmes supply their own title, palette, avatar position, panels and dimensions.
- `media/subtitles.py`, `media/story_subtitles.py` and `media.broadcast_subtitles.py` own shared text cleanup, timed caption allocation and format-specific ASS serialization. Subtitle timestamps must continue to derive from `NarrationTimeline`.
- `youtube_uploader.write_publish_bundle()` now records the shared QA report path. The preview publisher checks that report before creating a YouTube client or uploading any asset.

### Phase 3 — Production Orchestrator

- `scripts/orchestrator.py` provides a shared lifecycle/QA coordinator. Editorial content acquisition and programme-specific scene composition remain in the programme entry points; shared TTS batching, media validation, QA aggregation and publish-readiness decisions are delegated to common services.
- The orchestrator normalizes programme aliases (Daily, Story, Coin Special and Tutorial), records shared stages and merges the programme manifests produced by the existing renderers. This is an incremental migration boundary; it does not replace a working renderer with a risky all-at-once rewrite.

### Phase 4 — unified quality acceptance

- `media.broll_policy.attach_output_validation()` still performs the authoritative ffprobe stream/duration validation and frame/scene diagnostics, then passes the result into `ProductionOrchestrator`.
- `production_qa_report.json` merges main/Shorts output checks, visual-timeline and subtitle-timeline summaries, frame-motion/scene-relevance diagnostics, and the source/script completeness summary from `content_integrity_report.json`.
- Publishing is fail-closed unless the current programme's main MP4 has `status=passed` in the shared QA report. Shorts remain optional; a Shorts failure does not invalidate a technically valid main video.
- Visual motion, stock-scene relevance and subtitle/timeline findings remain explicit diagnostics. They are not silently treated as human visual approval; visual warnings do not override a successful main MP4 integrity check.
- The production QA report is attached to the programme GitHub Release and the temporary Actions preview artifact so it can be reviewed alongside the MP4 and manifest.
## Non-goals

- Do not force 16:9 and 9:16 to use identical layouts.
- Do not remove program-specific charts, data cards, storytelling structure, or editorial choices.
- Do not rewrite every renderer in one risky change. Migrate one shared capability at a time and keep every workflow runnable.

## Acceptance criteria

- A shared branding or media rule change reaches every applicable program without editing each program's local implementation.
- Each program entry point passes explicit configuration to shared services instead of carrying its own FFmpeg/Pillow implementation for shared behavior.
- Unit tests cover shared service behavior and integration tests cover all workflow entry points.
- A code-level test pass is not treated as proof of visual quality; generated MP4s must still be inspected.

- Renderers must derive spoken-segment start/end times from `NarrationTimeline`; local cursor arithmetic is reserved for visual-only animation offsets.

- Short-form subtitle, card animation, and speaker-state timestamps must be derived from the same `NarrationTimeline` segment boundaries.


## Rendered-video visual QA

All final-output validation now runs a lightweight, local FFmpeg frame sampler after the normal ffprobe stream/duration check. The sampler scales frames to 96×54 RGB, samples at a format-specific cadence (Shorts: 1.5 seconds; long-form: 6 seconds, expanded only as needed to cap work at 48 samples), and records average/minimum luminance, adjacent-frame difference, near-duplicate ratio, and near-black samples.

- `media/visual_qa.py` owns the pure frame-metric analyzer, per-format sampling profiles, and FFmpeg extraction.
- `media/broll_policy.attach_output_validation()` attaches results to every existing output manifest, so Daily, Minimal Story, Special Topic, Tutorial, and their Shorts inherit the same diagnostics without duplicating renderer code.
- Black-frame and likely-stalled-visual findings are warnings, not automatic render failures. FFmpeg absence or sampling errors are recorded as skipped diagnostics; the existing ffprobe validation remains authoritative for output integrity.
- Frame-motion QA and semantic scene-relevance QA run in independent error boundaries. A missing OpenCLIP model or scene-frame extraction error must not erase already-computed black-frame or still-run findings.
- Each output now receives a `visual_quality_status`, and the manifest includes an aggregate `visual_quality_summary` with frame warnings, rejected semantic samples, unavailable diagnostics, and per-output status. These findings remain advisory; ffprobe stream/duration validation remains the upload-integrity gate.
- Sampling cadence is format-aware. It does not impose a universal maximum slide dwell time, because chart explanation, storytelling, tutorial steps, and Shorts have different editorial rhythms.
- Frame statistics can reveal black or repeated imagery, but cannot establish semantic relevance, subtitle correctness, or text/host overlap. Those still require visual inspection of representative rendered MP4s; the manifest explicitly treats automated results as diagnostics, not human approval.


## Contextual mascot reactions

The shared host compositor supports optional emotion overlays for the existing cat/dog presenters. `media/emotional_reactions.py` derives reaction intervals from actual subtitle text and the same `NarrationTimeline` speaker intervals used by TTS.

- `cat_shocked_react.mp4` and `dog_shocked_react.mp4` remain optional root-level assets for sharp market declines/liquidations, breakouts/new highs/surges, and unusually large or unexpected data.
- `cat_think_nod_smug_ez.mp4` is a separate optional cat-only reaction for confident editorial moments: a prior judgement being validated, an analysis supported by data, or a key inference becoming clear. It is not triggered by generic positive words or hypothetical/negated statements.
- All reactions are scheduled from actual subtitle text against the same TTS speaker intervals, clipped to real narration time, and rate-limited independently. The cat nod can appear while either host is speaking, as a listener reaction.
- Missing optional clips never fail production; they leave the existing host animation intact. The shared circular mask and avatar position keep the animation inside the lower host area without covering slides or subtitles.
- Reaction reports record exact intervals, trigger phrases, and asset availability for subsequent production QA and learning.
- Daily Main/Shorts, Minimal Story Main/Shorts, Special Topic, and Tutorial Main/Shorts use the shared semantic scheduling rules. Landscape and portrait avatar compositions use the shared FFmpeg compositor; HTML-based Shorts use the same intervals on their browser-rendered host layers.
- Each render writes a `*_host_reactions.json` audit file with exact trigger text, timestamps, speaker intervals and asset availability.
- The optional reactions use the existing three MP4 assets and FFmpeg/browser playback only; no new API, model, secret or paid service is introduced.

## Extended rendered-frame QA

The rendered-frame sampler now also records the longest run of consecutive near-identical sampled frames. Its warning threshold is format-specific (4.5 seconds for Shorts, 24 seconds for long-form) and remains diagnostic-only. This flags possible frozen or overly static passages without imposing one editorial dwell-time rule on every show format. The same output-validation pass now samples a midpoint frame from up to 12 Pixabay-backed scenes in the final encoded MP4 and compares it with that scene's narration-derived visual query using the existing local OpenCLIP scorer. Results are written to `rendered_scene_relevance_qa`; mismatches are warnings, and unavailable model/runtime support is recorded rather than blocking a render. Native chart scenes are excluded from stock-footage scoring.


## Shared production runtime policy

`scripts/production.py` is the single source of truth for `TEST_MODE`, `ENABLE_YOUTUBE_UPLOAD`, and persistent production side-effect permission. Daily, Mini Story, Evergreen/Coin Special, AI model selection, and the YouTube client must use this policy rather than parsing environment variables independently. `TEST_MODE` always overrides upload permission, even if `ENABLE_YOUTUBE_UPLOAD=true`; callers may retain different safe defaults for upload (`true` in production entry points, `false` when constructing the YouTube client directly). Offline tests cover environment normalization and cross-entry-point adoption.


## Publishing preflight and workflow concurrency

- The YouTube preview publisher now calls `media.ffmpeg_utils.verify_media_output()` instead of maintaining a second, slightly different ffprobe implementation. Render-time and publish-time checks therefore share the same file, stream, duration, timeout, and finite-duration rules.
- Shorts are validated only when `UPLOAD_SHORTS=true`. A missing or damaged optional Shorts file cannot block a main-video-only publish when the operator explicitly disabled Shorts.
- Daily rendering, Mini Story, Evergreen/Special Topic, and YouTube publishing each have a non-cancelling GitHub Actions concurrency group. Duplicate runs for the same workflow/ref cannot concurrently overwrite the same Release bundle or compete for the channel's publish sequence.
- Regression tests enforce the shared environment policy, the concurrency groups, and the optional-Shorts preflight behavior.

## Narration-to-visual/subtitle alignment QA

The renderers now publish a shared utterance-level alignment contract in each B-roll manifest. Every record is built from the actual synthesized TTS segment start/end times, not estimated character counts.

- `media.broll_policy.build_narration_visual_alignment()` intersects each utterance with the active visual scene intervals and the exact subtitle event intervals. The mapping is many-to-many: one utterance may span several scenes, and one scene may support several utterances.
- Daily Main, Daily Shorts, Mini Story Main, Coin Special, Tutorial Main and Tutorial Shorts provide their actual TTS intervals. Tutorial broadcast subtitle generation returns the exact timed caption events used to write ASS, rather than reconstructing them later.
- Each utterance records speaker, text excerpt, start/end/duration, matched visual segment IDs, matched subtitle event IDs, and visual/subtitle time-coverage ratios.
- Missing visual or subtitle coverage below 95% creates a diagnostic warning and is added to the shared `narration_visual_subtitle_alignment` lifecycle stage. These warnings remain advisory; only the verified main MP4 controls publishing.
- The QA report retains per-manifest alignment details so a main video and its Shorts can be diagnosed separately. A code-level pass does not replace inspection of the rendered MP4 and representative timestamps.

## Production self-learning and diagnostic feedback loop (Phase 7)

Every completed render that produces the shared `production_qa_report.json` also generates `production_learning_report.json`. The learning report is embedded in the QA report as `learning_report`, so existing preview Release and Actions artifact uploads retain the evidence even if a standalone report is not separately downloaded.

- `scripts/production_learning.py` normalizes findings from narration/visual/subtitle alignment, visual timeline checks, rendered-frame diagnostics, OpenCLIP scene-relevance rejection, output validation and script-to-slide coverage.
- Findings retain source, issue code, message and available evidence such as utterance/scene identifiers, timestamps, similarity scores and coverage ratios. Missing evidence is left unknown rather than inferred.
- `assets/production_learning_history.json` stores a bounded history of the last 100 runs. The Daily, Mini Story and Tutorial workflows restore/save it through GitHub Actions Cache; repeated ingestion of the same run replaces its history row instead of inflating recurrence counts.
- The report analyzes the latest 30 runs and marks issue codes recurring when they appear in at least two runs. Three or more affected runs elevate the recommendation to a shared-core investigation.
- Recommendations are deterministic and evidence-based. This is diagnostic learning, not autonomous source-code mutation: it does not edit scripts, renderer code, workflow settings, secrets, or publish policy. A proposed fix must be reviewed and pass regression tests before it becomes production behavior.
- Learning failures are advisory and must never turn a technically valid MP4 into a failed render. The existing main-output validation remains the only technical publish gate.

The report is designed to be handed back for the next optimization cycle. Attach `production_learning_report.json` or `production_qa_report.json` to a follow-up review; the latter includes the full embedded learning report.

## Workflow failure diagnostics and learning (Phase 8)

The three primary scheduled/manual video workflows (Daily, Mini Story and Evergreen Tutorial) now preserve a failure snapshot even when the renderer exits before producing a normal QA manifest.

- Each renderer's stdout/stderr is captured to a temporary `production_render.log` while preserving the original non-zero exit status through `pipefail`.
- The renderer log is captured with `tee` and `pipefail`. Final `if: always()` diagnostics run after the workflow's normal publish/progress steps, so failures in later Release, artifact, cache or repository-update steps are also visible. A second snapshot runs after the learning-cache save to detect cache-save failures.
- The snapshot is written to `production_failure_report.json`. Error excerpts are redacted for common API keys, GitHub tokens, bearer credentials and secret-like assignments; the complete raw log is deliberately not uploaded.
- Failures are classified conservatively (external API/rate limit, FFmpeg/media, timeout, missing file, runner resource exhaustion, renderer failure or other workflow-stage failure). Classification is a heuristic label, not a claim of proven root cause.
- The failure finding is merged into `production_learning_history.json` using the same run/pipeline identity, so a failure after successful media QA does not erase the earlier QA findings or incorrectly change the MP4's technical status.
- If no QA report exists, a failure-only QA report is created with `publish_ready=false`; a failed main render cannot be treated as publishable.
- The failure snapshot and updated learning report are included in the existing preview paths where available and in a dedicated 14-day final Actions artifact. Diagnostic steps use `continue-on-error` and cannot mask the original renderer failure or independently fail a valid video run.
- The raw render log is not included in uploaded artifacts because third-party error messages can accidentally contain credentials. Only redacted excerpts and matched error lines are retained.

All three primary video workflows now share one GitHub Actions concurrency group. This both avoids competing CPU/FFmpeg/CLIP renders and serializes read-modify-write updates to the shared production-learning cache, preventing simultaneous Daily/Story/Tutorial runs from overwriting one another's newly learned history. The report captures named setup/build step outcomes and the renderer log; it does not yet download every earlier GitHub-hosted runner step log. A later extension can add narrowly scoped job-log API retrieval if the failure snapshots show that more setup-step detail is necessary.

## Phase 9 — B-roll discovery budgets and runaway protection

The 2026-12-01 Mini Story run `46559801959` was manually cancelled after approximately 2h18m. Its job log shows this was not an infinite loop: it planned 37 B-roll scenes and made 191 Pixabay video-search requests, considered 2,154 metadata candidates, ran 1,203 OpenCLIP video-screen checks and built 33 reels before cancellation. The work was finite but far too expensive per episode; repeated scene-level fallback searches multiplied the cost.

The shared engine now applies hard per-process/per-episode limits through `media/broll_budget.py`:

| Resource | Default episode limit |
| --- | ---: |
| Pixabay API requests (video + image, including retries) | 48 |
| Pixabay image API requests (subset of the total) | 12 |
| OpenCLIP video candidate checks | 180 |
| OpenCLIP image checks | 36 |
| Media downloads | 60 |
| B-roll discovery elapsed time | 25 minutes |

Additional controls:
- Each video reel may search at most two query phrases, and its online candidate pool is capped at 10 instead of collecting 36–48 candidates.
- API retries are reduced from two retries to one retry. Each actual attempt consumes the shared request budget.
- Local-library checks, online candidate checks and image fallback checks consume the same relevant visual-score budgets; a cache hit is not allowed to bypass the compute limit.
- Image fallback searches at most two queries and two image types, with bounded cached candidates. It is optional enrichment, not a second unbounded search path.
- Budget reservations are thread-safe and shared by the video and image providers. The budget resets when a new episode's B-roll rotation is reset.
- Once any relevant budget or the 25-minute B-roll clock is exhausted, the engine stops provider requests and returns to the existing native animated background. It does not fail the video just because stock footage is unavailable.
- The Mini Story GitHub Actions job now has `timeout-minutes: 120` as a final outer safety net.
- The per-episode budget snapshot is included in the B-roll audit summary so future QA/learning reports can show how much time, API, download and CLIP capacity was consumed.

The limits can be tuned through `BROLL_MAX_API_REQUESTS`, `BROLL_MAX_IMAGE_API_REQUESTS`, `BROLL_MAX_VIDEO_SCORES`, `BROLL_MAX_IMAGE_SCORES`, `BROLL_MAX_DOWNLOADS` and `BROLL_MAX_SECONDS`. Values are non-negative integers; invalid values fall back to safe defaults. These are caps, not targets.

## Phase 10 — mandatory post-render editorial quality verification

A successful render and a valid MP4 are necessary, but they do not prove that the finished programme is editorially correct. Every output passed to `attach_output_validation()` now receives a separate `production_quality_audit` after FFprobe and rendered-frame checks.

The report keeps technical integrity and editorial quality as separate dimensions:

1. **Video / timeline bounds** — compare the normalized visual timeline with the actual FFprobe duration; flag negative starts or scenes extending beyond the finished video. Intentional intro/outro margins are recorded, not automatically treated as errors.
2. **Narration / visual / subtitle timing** — use the actual TTS utterance start/end intervals and compute overlap against each slide/scene and subtitle event. Missing or partial coverage is reported by utterance and timestamp.
3. **Narration / subtitle text** — compare the concatenated actual TTS text with the timed subtitle-event text after removing ASS/HTML markup and punctuation. The default similarity warning threshold is 0.80.
4. **Narration / slide content** — preserve the actual slide/card text in each visual timeline record, map the TTS utterances overlapping that slide, and calculate CJK-bigram / Latin-token overlap. This is a conservative screen for wrong-page or unrelated-slide mistakes, not a semantic proof; the report explicitly labels it as a heuristic.
5. **Rendered video / visual relevance** — carry forward the existing sampled-frame checks for black/stalled frames and OpenCLIP scene-to-query relevance. Skipped or unavailable checks are marked `not_checked`, never silently counted as a pass.

Each output receives a `production_quality_audit` object with dimension-level status, counts, timestamps, evidence and findings. The unified `production_qa_report.json` adds a `post_render_editorial_quality` stage, per-output audits and warnings. `production_learning_report.json` ingests these findings so recurring subtitle, slide, timing and rendered-scene issues become actionable next-run recommendations.

Quality findings are advisory and do not invalidate an otherwise technically valid MP4 or unexpectedly block the existing publish flow. Missing evidence is reported as `partial` / `not_checked`, not `passed`. The technical publish gate remains separate.

### Mini Story output-specific correction
- The post-Shorts asset-inventory refresh previously rebuilt `story_broll_manifest.json` without carrying forward the original `narration_segments`; this could erase the main video's utterance-level alignment evidence just before final validation.
- The refresh now preserves the complete original `extra` object.
- Mini Story Shorts now writes its own `story_short_broll_manifest.json`, with its own rebased narration intervals, subtitle events, visual intervals and slide text. Main and Shorts are independently audited against their own timelines and actual MP4 outputs.

### Phase 10 validation
- Added tests for clean cross-modal alignment, subtitle-text mismatch, visual timeline overflow, slide-text relevance and missing-evidence handling.
- Added a learning-history test proving post-render findings are retained even when the MP4 itself passed.
- The validation workflow compiles the new audit module and runs the complete test suite.
- No live production render or YouTube upload is started by these code changes.

## Phase 11 — episode-scoped candidate reuse and OpenCLIP cache

To reduce repeated provider requests and repeated CPU-heavy visual screening across scenes, the shared B-Roll engine now maintains an episode-scoped discovery pool:

- Successful Pixabay video query results are retained in memory for the current episode, keyed by normalized query and orientation. Repeating an identical query returns the cached hits without another HTTP request.
- Candidates discovered for an earlier scene may be re-scored against a later scene's metadata query and reused as unspent candidates when their title/tags still pass the metadata relevance gate. The final selected media IDs remain unique within the episode and are still checked by OpenCLIP against the current scene query. This reuses discovery work, not an already-used final clip.
- An exact query that returned no hits or exhausted its retry policy enters a per-episode cooldown. The same phrase is skipped for the rest of that episode rather than repeatedly contacting Pixabay from every slide.
- Query cache hits, cooldown skips, cross-scene candidate-pool reuse and actual provider requests are counted separately in the B-Roll audit summary.
- Add process-local LRU caches for OpenCLIP video and image checks, keyed by absolute file path, modification timestamp, file size and normalized query phrases. File changes or query changes naturally invalidate a cached result.
- A cached OpenCLIP result is reusable even after the uncached visual-score budget is exhausted; cached checks do not consume another CLIP budget unit. New file/query combinations still consume the episode budget before model inference.
- Cache size is bounded to 512 entries per media type. Caches reset with the Python process; the episode-scoped Pixabay query/candidate cache resets at the start of each new episode.

The cache does not bypass the visual acceptance threshold, reuse a clip already assigned elsewhere in the episode, lower relevance requirements, or turn a failed visual model check into an acceptance. It only avoids repeating work whose exact inputs have already been checked.


## Learning from unavailable QA evidence

The production learning report records frame-analysis and scene-relevance checks that were skipped or unavailable as separate infrastructure/evidence findings. These findings generate recovery recommendations but are not counted as rejected B-roll queries. Only an actual semantic rejection may demote a search phrase; unavailable model or frame evidence must never train the asset selector as if the asset were irrelevant.


## Phase 12 — internal timeline integrity surfaced in post-render QA

- The post-render quality audit now exposes visual interval gaps, overlaps, non-positive durations and declared-duration mismatches as a dedicated dimension.
- Subtitle interval integrity is audited independently: out-of-window events, overlapping caption events and uncovered narration windows are reported with exact time ranges.
- Subtitle coverage is clipped to the narration window before calculating the ratio. Captions placed before/after speech can no longer inflate the apparent coverage score.
- Timeline defects remain advisory quality findings; they do not silently convert an otherwise valid MP4 into a technical render failure. Missing timeline evidence remains `not_checked`.


## Phase 13 — final-audio ASR sampling configuration and coverage

- The final MP4 ASR audit now applies `ASR_WINDOW_SECONDS` to narration-chunk selection; previously the setting was read but did not affect the selected windows.
- Sample count, window length and similarity threshold are range-checked with safe defaults, so malformed environment values do not crash QA.
- The report records requested sample settings, actual sampled seconds, narration span and the fraction of the narration timeline covered by ASR samples.
- This remains sampled local ASR evidence, not full-episode transcription or a substitute for listening review.


## Phase 14 — per-scene asset identity and B-roll diversity

- Main visual timeline records the exact source asset IDs assigned to each slide, not only aggregate asset/clip counts.
- Post-render QA reports source assets reused across multiple scenes as a separate visual-diversity dimension.
- Pixabay still-image fallback receives the current episode's used image IDs and library keys, preventing the same cached or newly discovered photo from being assigned repeatedly to later scenes.
- Asset diversity remains advisory: repeated IDs are reported with scene numbers for review; no relevance threshold is weakened and no external service is added.


## Phase 15 — activate varied camera motion and scene entrance transitions

- Daily main slides now pass the storyboard's camera motion to both the B-roll reel and the HTML slide-motion controller. Missing/auto values rotate through a deterministic zoom/pan sequence instead of every page defaulting to zoom-in.
- Daily and Mini Story slides use the same transition resolver. Missing transitions rotate through fade, dissolve, wipe and cut; explicit valid storyboard choices are preserved.
- Entrance transitions animate the content frame/lower panel, not the full stage, so the B-roll background remains visible and does not flash to black.
- The transitions are short entrance treatments, not cross-fades between separate MP4 files. They use the existing Playwright/Web Animations API and honour reduced-motion preferences and capture playback speed.
- Motion and transition choices are retained in the daily visual timeline for later QA review.


## Phase 16 — preserve final-audio ASR coverage evidence and learn unavailable checks

- The post-render quality report preserves the requested ASR sample count/window, actual sampled seconds, narration timeline span, actual spoken duration and sampled coverage ratio.
- ASR coverage ratio uses the union of actual narration intervals as its denominator, excluding silence gaps while retaining the full timeline span as a separate metric.
- If final-audio ASR is skipped or unavailable, cross-run production learning records an explicit evidence-availability finding with the reason and configuration. It does not create a false ASR mismatch or claim that narration failed.
- The recommendation points to local faster-whisper, FFmpeg audio extraction and the ASR enablement setting; no paid speech service or new dependency is introduced.


## Phase 16 — post-render motion/transition variety audit

- Daily Main and Mini Story visual timelines retain each scene's camera-motion and entrance-transition choice.
- The post-render QA report summarizes motion and transition distributions and flags a single camera move or animated entrance dominating more than 80% of at least five scenes.
- Neutral hard cuts are excluded from animated-transition repetition scoring; a report with no motion/transition metadata remains `not_checked`.
- Repetition findings feed the cross-run learning report with deterministic recommendations. The audit does not randomly change editorial choices or penalize deliberate explicit settings.


## Phase 17 — validate the resolved slide-motion and transition contract

- The Daily Main visual timeline now retains the resolved camera motion and transition exactly once; an older duplicate dictionary key that overwrote the resolved motion is removed.
- Timeline normalization preserves transition metadata alongside motion.
- Post-render QA reports per-scene motion/transition coverage and the distribution of applied effects. Partial metadata becomes a learning finding; fully absent metadata is marked not checked rather than passed.
- This validates the renderer contract and its report evidence. It does not claim a human visual review of the resulting MP4.


## Phase 18 — structured process-flow slide layout

- Daily Main now has a first-class `process_flow` layout for sequential/cause-and-effect explanations, distinct from the existing `timeline_steps` layout.
- The validated schema accepts up to four structured nodes with separate labels and details; each node and connector is revealed in sequence.
- Invalid or incomplete flow data falls back to a normal impact slide rather than rendering empty arrows or blank cards.
- The renderer escapes all LLM-provided labels/details, keeps node count bounded, and uses responsive node sizing.
- Existing timeline, comparison, chart and Mini Story layouts remain available.


## Daily visual-quality redesign (December 2026)

- The episode intro headline is derived from the current editorial lead/core conflict or first selected story title; channel identity remains as a prefix, not a repeated generic headline.
- Daily editorial prompts permit process-flow slides and prioritize non-repeating layouts. Real footage is normally composed in a side panel when explanatory text is present; full-bleed footage is reserved for scene-led moments with little text.
- Missing storyboard composition for B-roll defaults to a side panel rather than placing text over a full-screen moving background.
- Daily slide typography is reduced to restore information hierarchy and prevent oversized text from dominating the canvas.
- Shorts use timed hook → conflict → evidence/context → CTA beats. One visual beat is emphasized at a time, with boundaries derived from synthesized narration duration, instead of displaying every talking point simultaneously.
- These code-level changes are not visual approval. Representative TEST_MODE main and Shorts MP4s must be rendered and inspected before release.


## Editorial visual publication gate

- FFprobe success alone is no longer sufficient for publication. A main output with a warning from rendered-frame/scene-relevance QA is blocked.
- The main output is also blocked when the post-render audit marks any of these dimensions as warning: visual asset diversity, visual motion diversity, rendered visual integrity, or rendered scene relevance.
- Content-integrity warnings and unavailable optional diagnostics remain visible as advisory evidence; they are not silently relabelled as a pass. The gate is intentionally scoped to severe, machine-detected visual defects to avoid blocking on every non-critical editorial warning.


## Editorial slide-system expansion (December 2026)

- The daily slide schema now supports three additional evidence-first layouts: `timeline` for dated/ordered events, `bar_comparison` for 2–4 numeric values that share the same unit and reporting period, and `metric_spotlight` for one key figure with an optional baseline and interpretation.
- Bar comparisons reject non-numeric values and mixed units; K/M/B suffixes are parsed for scale while the original display value is preserved. Bars are revealed and animated when their narration node becomes active, not as an unrelated decorative animation at slide start.
- Timeline events and metric spotlight blocks use the same narration reveal sequence as existing cards. Missing or malformed structured data falls back to a safe quote layout rather than inventing numbers or drawing an empty chart.
- Three-card metric layouts use a balanced three-column grid; two/four-card layouts remain two columns.
- Production QA now measures layout diversity from the rendered visual timeline. Five or more scenes with fewer than three distinct layouts, or excessive adjacent repeats, produce a warning and block main-video publication through the existing visual-quality gate.
- This is a more expressive slide system, not a guarantee that every AI-produced slide will use every layout. The prompt directs layout choice by evidence type and the QA gate rejects sustained monotony.


## Phase 19 — one shared production execution core for Daily and Mini Story

`media/production_core.py` is now the execution boundary used by both requested long-form pipelines and their optional Shorts. The programmes still own their editorial prompts, page/slide layouts, charts, narration wording, and format-specific capture; they no longer maintain separate implementations for the following execution services:

- **TTS batching:** Daily Main, Daily Shorts and Mini Story use `ProductionCore.synthesize_segments()`, which delegates to the validated shared TTS worker pool and records consistent stage telemetry.
- **Grouped story TTS:** Mini Story submits all page dialogue groups through one bounded five-worker batch, then restores the original page order before page-audio assembly. It preserves per-page audio/reveal timing while removing the old page-by-page serial TTS wait.
- **Narration records:** both main renderers use the same `append_narration_segment()` helper to update `NarrationTimeline` and emit canonical utterance records.
- **Scene assets:** Daily Main/Shorts and Mini Story Main/Shorts use `resolve_scene_asset()` for B-roll retrieval, episode-scoped optional reuse, cache-key separation by query/orientation/duration/motion, and ffprobe video-stream validation. Each renderer still decides whether an asset is optional and what native visual fallback to show.
- **Main output finalization:** Daily Main and Mini Story Main now use the same `finalize_narrated_output()` sequence: voice/bed mix, narration-driven mascot reaction scheduling, shared host compositor callback, expected-duration ffprobe validation, and content-integrity update.
- **Optional Shorts isolation:** both programme entry points use the same optional-render wrapper. A Shorts failure removes only its partial Shorts file and does not invalidate a completed main video.
- **Output acceptance:** both programmes use the same `ProductionCore.validate_output()` wrapper for final MP4 stream and expected-duration checks.

The Daily entry point creates one `ProductionCore` per episode and passes that same instance through Main and Shorts. Mini Story does the same, so its main/vertical scene assets share one episode-scoped resolver while remaining separated by orientation and duration. The existing B-roll engine's semantic scoring, uniqueness rules and provider fallback remain authoritative; this layer does not lower relevance thresholds or invent substitute footage.

This phase does not force Daily and Mini Story into one slide template, alter their editorial content, remove chapter completeness checks, or change upload permissions. Special Topic and Tutorial already use the same lower-level TTS, timeline, B-roll, branding, host-compositor and FFmpeg services; their migration to the higher-level `ProductionCore` adapter remains incremental rather than duplicating those services again.

### Validation boundary

- Unit tests cover grouped TTS ordering, empty-page rejection, narration-clock records, B-roll cache/ffprobe validation, shared finalization and optional-Shorts isolation.
- Cross-entry-point tests require Daily Main, Daily Shorts and Mini Story Main/Shorts to call the same `ProductionCore` services.
- CI success validates code contracts and media primitives only. A representative TEST_MODE render of both Daily and Mini Story is still required to confirm actual slide/narration sync, visual quality, runtime and final MP4 output. No production render or YouTube upload is started by this change.


## Phase 20 — one episode/output lifecycle and report contract for Daily + Mini Story

The Phase 19 core is extended from shared helper calls into one explicit episode/output lifecycle:

- Each programme creates one `ProductionCore` per episode. The core owns the episode reset, scene-validation/cache reset and named output registry.
- Daily Main, Daily Shorts, Mini Story Main and Mini Story Shorts open named `main` / `short` scopes through `begin_broll_output()`. Renderers keep the returned scope local; they no longer attach mutable ad-hoc scope attributes to the core or expose the engine ledger to the orchestrator.
- Per-output reports are registered by the core. The episode aggregate is generated from that registry and includes each successful output's manifest path, source assets, isolated search audit, search summary, statistics and visual-timeline summary.
- Daily and Mini Story now use the same episode aggregate manifest and audit-sidecar schema. Daily no longer slices the engine's mutable manifest/audit/statistics by hand; Mini Story no longer calls the lower-level report writer directly.
- The audit sidecar preserves the existing top-level `summary`, `stats` and `search_audit` fields for downstream learning compatibility, while adding an `outputs` map containing each output's own search audit and source assets.
- Daily Shorts now registers its output report only after final MP4 validation. A failed optional Shorts render therefore cannot appear as a successful output in the episode report. Mini Story Shorts already follows this order.
- Daily Shorts final MP4 validation now goes through `ProductionCore.validate_output()`, the same acceptance boundary used by Daily Main and both Mini Story outputs.
- Cross-entry-point tests enforce named scopes, independent output audit/statistics, one aggregate report contract, output registration order, and the absence of direct B-roll ledger access from the four renderers/orchestrators.

### Architecture boundary after Phase 20

The shared core owns execution policy and lifecycle, not editorial sameness. Daily and Mini Story may still differ in source research, narration, slide/page schema, 16:9 versus 9:16 composition, subtitle design, animation and Shorts story selection. Those are inputs and callbacks to shared services. TTS batching, narration-clock records, B-roll retrieval/validation/de-duplication, output scopes, final media acceptance, optional-output isolation and episode reporting must not be reimplemented by a programme.

### Validation status

The complete repository validation workflow includes actionlint, FFmpeg availability, Python compilation and `python -m unittest discover -s tests -v`. CI is required before merge. Even a green test suite does not prove rendered visuals: safe TEST_MODE renders of Daily and Mini Story Main/Shorts must still be inspected before production readiness is declared. No production render, DCA ledger update or YouTube upload is triggered by this architecture change.


## Shared narrated episode segment assembly

Daily and Mini Story now enter the same `media/episode_assembly.py` contract
for validating ordered intro/scene/outro inputs, writing the concat manifest,
running the shared FFmpeg concat operation, and confirming a non-empty base
video. Daily keeps its stream-copy sequence without explicit per-scene durations;
Mini Story keeps its explicit frame-derived durations. The assembler does not
retime, re-encode, alter scene order, or change either programme's editorial
timeline.


## Shared portrait Shorts capture lifecycle

Daily Shorts and Mini Story Shorts now use `BrowserVideoCapture` for the
Playwright recording context, viewport/recording dimensions, context shutdown,
recording-path resolution and temporary-directory lifetime. Each programme
retains its own HTML composition, animation/reveal clock, preroll strategy,
subtitle event construction, FFmpeg filter graph and editorial selection logic.
The recording is encoded before the shared temporary directory is released.

Mini Story Shorts also uses `assemble_episode_segments` for its ordered
vertical scene clips, preserving each rendered clip's narration duration.
This shares input validation and concat-manifest handling without changing
page-selection policy, subtitle rebasing, speaker/reaction timeline or final
portrait output checks.

## Shared workflow environment

Daily and Mini Story call the same composite action at
`.github/actions/prepare-production-environment/action.yml` for analytics,
production-learning, B-roll-history and encrypted media-library cache restore.
The optional media-library encryption key is passed as an explicit action input;
the composite action does not read repository secrets directly.

Programme-specific workflow behavior remains outside the action: triggers,
checkout depth, Daily RSS rules, Mini Story narration controls, build commands,
CLIP cache mode, upload settings, preview release names, artifact contents and
cache-save conditions remain owned by their respective workflows. In particular,
Daily keeps its CLIP cache save/restore mode while Mini Story keeps restore-only
behavior; that difference is intentionally preserved.

## Programme QA profiles

Post-render transcript, subtitle, narration/visual timeline and slide-relevance
audits use one shared engine with explicit `daily` and `minimal_story` policy
profiles in `media/production_profiles.py`. Both profiles initially retain the
existing thresholds (subtitle similarity 0.80, slide lexical relevance 0.05,
timing tolerance 0.50s), so this extraction does not relax or tighten checks.
Warnings remain advisory and missing evidence remains `partial`, never a false
pass. Future programme-specific threshold changes must be supported by QA
reports and regression tests. Frame sampling cadence remains format-specific
(main vs Shorts) in `media/visual_qa.py`.


## Shared ProductionPlan contract across all programme entrypoints

Daily, Mini Story, Special Topic and Tutorial now normalize their own editorial
inputs into the same validated `ProductionPlan` before beginning an episode.
The plan records programme identity, title, aspect ratio, scene IDs/titles,
scene layout/query metadata where available, narration speaker/text and the
programme QA profile. Special Topic retains its tuple-based slide contract;
Tutorial retains generated lesson cards and per-card dialogue groups.

The plan is descriptive and validation-oriented: it does not replace the
programme-specific prompts, slide templates, chapter selection, narration
timing, asset policy, animation, audio mix or FFmpeg composition. The core
validates the plan against its pipeline before resetting/starting the episode.
Shorts remain output-specific and continue using their existing vertical
rendering and QA paths.


## Shared TTS stage coverage

Special Topic now routes dialogue synthesis through
`ProductionCore.synthesize_segments()`, matching Daily, Mini Story and
Tutorial. The programme-specific Neural2/Wavenet voice mapping, speaking rate,
text normalization, pronunciation callback, segment naming and bounded worker
count remain owned by Special Topic. The shared core owns stage timing and the
common segment synthesis orchestration; this does not change voice selection
or generated audio content.


## Shared scene execution boundary coverage

All four main-video programme renderers now execute their programme-specific
scene render callback through `ProductionCore.render_scene()`: Daily slides,
Mini Story scenes, Special Topic's opening lead and data slides, and Tutorial
lesson cards. The core owns stable scene identity, render-stage telemetry and
fresh non-empty output acceptance. Each programme still owns its HTML/CSS,
visual composition, browser behavior, FFmpeg filters, timing and fallback
design. This boundary does not force a common visual template.


## Shared assembly and Shorts finalization coverage

Special Topic and Tutorial main-video segment sequences now use
`media.episode_assembly.assemble_episode_segments()`, the same validated
concat boundary already used by Daily and Mini Story. Their original ordered
intro/lead/scene/outro filenames and concat-demuxer behavior are preserved.

Tutorial Shorts now use `media.short_output.finalize_short_output()`, matching
Daily and Mini Story. It retains the 1080×1920 portrait output, silent
three-second mascot outro, existing narration duration and 0.5-second
final-duration tolerance. Its outro artifact has a Tutorial-specific filename
to avoid collisions with other programme outputs.


## Shared narrated main-output finalization

All four main-video programmes now use
`ProductionCore.finalize_narrated_output()` for the final audio mix, mascot
reaction schedule, host/avatar composite, final media acceptance and content
integrity update. Programme-specific audio mixing and avatar compositors remain
callbacks, so Tutorial retains its lesson-specific compositor and Special Topic
keeps its existing pre-mixed narration soundtrack without re-encoding it.
The core accepts an optional reaction-report pipeline label to preserve each
programme's established report identity.


## Shared YouTube publishing coverage

Special Topic now uses `youtube_uploader.upload_episode_outputs()` rather than
calling the YouTube Data API directly. Its title, market context, chapter
timestamps, tags and B-roll attribution remain programme-specific. The shared
uploader supports the existing unlisted privacy policy and can disable
engagement comments and playlist insertion where a programme's current policy
does not include them. Main upload and thumbnail status now use the same
metadata sanitization and upload confirmation path as the other programmes.


## Shared optional Shorts rendering and QA

Daily, Mini Story and Tutorial now run optional Shorts rendering and validation
through `ProductionCore.render_optional_output()`. The shared boundary treats
rendering and post-render acceptance as one optional stage: a failed render or
failed portrait/duration check removes only the Shorts artifacts and records a
warning, while the already accepted main episode continues. Tutorial supplies
its additional temporary visual file for cleanup; Daily and Mini Story retain
their existing output paths and QA tolerances.


## Shared GitHub Actions production environment

Daily, Mini Story and Tutorial workflows now use the same
`.github/actions/prepare-production-environment` composite action for
analytics, production-learning, B-roll history and encrypted reusable-media
cache restoration. Tutorial keeps its separate CLIP model cache and all
programme-specific environment variables, render command, upload controls,
progress writes, release artifacts and post-run cache persistence.


## Canonical Tutorial B-roll publish manifest

Tutorial now writes `tutorial_broll_manifest.json` through
`ProductionCore.write_broll_episode_report()` during the render lifecycle.
The publish-bundle stage reuses the B-roll attribution text returned by that
same renderer instead of independently rebuilding a second manifest from the
global B-roll engine. The existing `tutorial_broll_episode.json` and
`tutorial_broll_audit.json` outputs remain intact for QA and diagnostics.
Daily and Mini Story rendering and publishing entry points are not changed by
this consolidation.


## Shared production cache persistence

Daily, Mini Story and Tutorial now use
`.github/actions/persist-production-media` for post-render B-roll history
and encrypted reusable-media-library persistence. The action preserves the
existing cache keys and TEST_MODE gate. Mini Story retains its additional
empty-library protection; Daily and Tutorial keep their prior save policy.
Production-learning history remains a separate later step so its existing
failure-diagnostics ordering is unchanged.


## Shared Tutorial YouTube publishing

Tutorial now delegates main-video upload, thumbnail handling, optional Shorts
upload and upload-failure isolation to `youtube_uploader.upload_episode_outputs()`.
Its lesson title, chapter description, tags, Shorts copy and custom evergreen
playlist remain programme-specific inputs. The shared uploader accepts custom
Shorts descriptions/tags and playlist policy, preserving the Tutorial-specific
unlisted privacy, metadata asset labels and the existing playlist insertion
order. Daily, Mini Story and Special Topic retain their existing defaults.


## Shared GitHub Release preview publishing

Daily, Mini Story and Tutorial keep their own preview tags, titles and explicit
artifact allowlists, but now call `scripts.publish_preview_release` for the
common release lookup/create/upload sequence. Daily's legacy filename
normalization remains supported. The workflow-level success, non-TEST_MODE and
required-main-video gates remain in place; the shared publisher skips missing
optional artifacts and preserves the existing per-programme release assets.


## Shared Release-preview publishing

The manual GitHub Release preview publisher delegates the main upload,
thumbnail, optional portrait Shorts, playlist and first-comment steps to
`youtube_uploader.upload_episode_outputs()`. The preview bundle remains the
source of truth for each programme's title, description, tags and first
comment; the selected privacy status is passed through unchanged. Shorts
failure is isolated after a successful main upload, and the preview publisher
retains its QA preflight before creating the YouTube client.


## Shared narration-audio assembly

Daily, Mini Story, Special Topic and Tutorial main narration now use
`ProductionCore.assemble_audio_segments()` for ordered audio manifests,
input/output acceptance and concat telemetry. Their existing filenames,
segment order, optional intro handling, outro pause/music placement and FFmpeg
stream-copy behavior are preserved. Mini Story retains its absolute-path
manifest convention; the other main pipelines retain relative paths. Daily
Shorts continues to decode its segments to 48 kHz stereo PCM to avoid MP3
encoder-delay truncation, but now uses the same core manifest and validation
boundary. Tutorial Shorts also uses the shared boundary without changing its
audio format or timing.
