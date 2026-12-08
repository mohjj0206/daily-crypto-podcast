# Rendering performance and capture timing

## Mini Story accelerated capture

Mini Story now shares the validated SLIDE_CAPTURE_SPEED policy with the daily slide renderer (default 2.0x, clamped to 1.0x–2.0x). The browser records only the accelerated reveal interval after trimming the page-setup lead-in; FFmpeg retimes the captured frames back to the original narration duration. The reveal clock, Web Animations, and embedded video playback use the same scale.

The output slide duration remains the authored narration duration. No narration, subtitle, B-roll relevance threshold, asset budget, or QA check is shortened or skipped.

## Stage telemetry

B-roll now records total reel time plus separate Pixabay search, asset download, and OpenCLIP screening durations. Mini Story records browser setup, B-roll decode, accelerated motion capture, FFmpeg encode, and total per-slide time. Use these stage measurements to identify whether the next bottleneck is network/provider latency, visual screening, browser capture, or encoding before enabling concurrency.

## Validation boundary

The validation suite includes a synthetic FFmpeg retiming test that checks a 2-second capture becomes a 1-second segment while retaining a 1-second output timeline. This is a deterministic timing regression test, not a substitute for visual review of a real episode. Production rendering and YouTube upload remain separate, explicitly triggered operations.


## B-roll bottleneck observability

The B-roll pipeline now measures local asset-library lookup, episode candidate reuse, ffprobe duration checks, compact library-clip encoding/registration, Pixabay search, downloads, OpenCLIP screening, and total reel processing. Telemetry summaries retain overall stage statistics and add pipeline-specific timing, pass/fail counts, and a ranked slow-stage shortlist. These measurements are intended to establish a real baseline before introducing concurrency or changing media quality settings.


## In-process media catalog cache

The media asset library now retains parsed catalog records for the lifetime of the production process. Repeated scene/reel searches reuse the parsed records instead of reopening every JSON metadata file. Catalog writes update the cached record, and pruning removes evicted entries from the cache. The cache is process-local only: it is not persisted between workflow runs and does not change asset ranking, license filters, or visual-relevance thresholds.


## Long-form rendered visual QA sampling

Main-programme frame sampling now allows up to 360 low-resolution samples rather than 48, while retaining the six-second target cadence when the episode length permits. If a longer programme still forces a wider interval, the report records the actual interval, marks the sampling resolution as limited, and raises an explicit advisory warning even if sampled frames show no freeze. The still-frame warning threshold is raised to at least three actual sample intervals, preventing a sparse sample sequence from implying that a 24-second freeze was reliably checked. This is an explicit detection limit, not a pass on unobserved frames.


## YouTube publish preflight is fail-closed

The manual preview publisher now requires an explicit QA report path in `publish_bundle.json`. A missing/blank path is rejected before media probing or YouTube client creation, and the report must match the selected pipeline and pass the shared main-video technical gate. This prevents a malformed or legacy bundle from silently bypassing the production QA gate. Advisory editorial findings remain visible in QA and are not silently reclassified as technical failures.


## Rendered scene relevance evidence status

The post-render quality audit distinguishes a successful scene check from unavailable CLIP/frame evidence. All-unavailable samples are reported as `not_checked`; a mixture of accepted and unavailable samples is `partial`; rejected scene matches remain `warning`. An attempted sample count alone is never treated as proof of successful semantic validation. Overall quality status preserves both `partial` and `not_checked` dimensions instead of turning them into a pass.


## B-roll scene QA samples the actual B-roll window

A rendered slide can combine a Pixabay clip with a native-motion tail. Scene relevance QA now samples the midpoint of the recorded B-roll interval, not the midpoint of the entire slide, so it does not accidentally judge the native tail against the B-roll search query. A scene explicitly reporting zero B-roll seconds is excluded from CLIP scene checks.


## Measured Mini Story baseline and avatar compositor tuning (2026-12-08)

Run 47802999398 rendered a 23:15 main episode and an 86-second Short. The complete GitHub Actions run took 3,106 seconds (about 51.8 minutes). Its nested stage telemetry recorded:

| Stage | Total time |
|---|---:|
| Final avatar mux / host composite | 860.79 s (14.3 min) |
| Scene render (17 scenes) | 988.41 s (16.5 min) |
| Browser capture (18 captures) | 761.02 s (12.7 min) |
| Motion capture (18 captures) | 730.03 s (12.2 min) |
| B-roll engine operation (19 calls) | 470.58 s (7.8 min) |
| OpenCLIP screening (72 samples) | 69.19 s |
| Pixabay search (12 calls) | 2.63 s |
| Asset download (22 calls) | 9.48 s |
| TTS synthesis | 16.17 s |

These stages are nested and overlap; their totals must not be added to estimate wall-clock time. This run predates the Revideo production activation merged in PR #304. The current Daily and Mini Story workflows set REVIDEO_ENABLED=true, so the old browser/motion-capture numbers are a pre-Revideo baseline, not a measurement of the current renderer. The Revideo production smoke proves its four renderer paths work, but it is not a full-episode performance benchmark. No end-to-end speedup is claimed until a later approved full render is measured.

The avatar mux is independent of the slide renderer and remains a material cost. The previous FFmpeg graph forced filter_complex_threads=1 and opened a separate copy of cat_think_nod_smug_ez.mp4 for each selected reaction. The compositor now uses bounded filter-graph parallelism (default up to two threads, capped by detected CPU count and configurable with AVATAR_FFMPEG_FILTER_THREADS) and decodes the shared nod/smug source once before splitting it into per-event branches. Reaction intervals, both hosts, subtitles, video duration, and the existing long-episode reaction policy remain intact. The stage report now records filter_threads and nod_smug_decode_streams so the next approved render can measure the actual impact.

The B-roll telemetry also shows that raw Pixabay search/download latency is small compared with total reel-operation time. Future B-roll speed work should profile local clip preparation, probing, and FFmpeg reel assembly rather than simply raising network concurrency or weakening OpenCLIP relevance checks.
