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
