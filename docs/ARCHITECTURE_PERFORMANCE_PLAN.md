# Production architecture and performance plan

Audit baseline: `main` at `47da4b120343a89b7584ce8e976744d3758cfe03` (2026-12-08).
This is an evidence-based engineering plan, not a claim that end-to-end video validation has passed.

## Runtime boundaries

- Daily: `.github/workflows/render.yml` -> `build_and_upload.py`.
- Mini Story: `.github/workflows/minimal_story.yml` -> `build_minimal_story.py`.
- Special Topic: `.github/workflows/special_topic.yml` -> `build_special_topic.py`.
- Revideo is the enabled headless scene renderer in Daily and Mini Story. The pinned Node packages belong in the immutable production container image; render jobs only verify the installed contract and run the pixel/OCR smoke render.
- NotebookLM is an auxiliary research and visual-source provider. It must never become a hard prerequisite for script generation, rendering, QA, or YouTube publishing. Its browser-auth and Studio operations remain isolated behind optional adapters; deterministic native visuals and existing B-roll remain available when it is unavailable.
- The production image currently contains the optional NotebookLM SDK/PDF runtime because the active production paths may call NotebookLM Q&A and Studio page extraction. Do not remove those packages from the image until the workflow has an explicit, tested dependency gate or a separate cached add-on image. The standard-library OAuth source sync does not require that SDK.

## Verified repository scale

At the audit baseline, the recursive main tree contained 305 tracked files (about 26.5 MB by Git blob sizes), including 208 Python files. Largest production modules included:

| File | Approx. source size | Responsibility to separate |
|---|---:|---|
| `build_minimal_story.py` | 116 KB / 2,285 lines | orchestration, story preflight, main render, Shorts, publishing |
| `media/slide_renderer.py` | 93 KB / 1,758 lines | slide layout, browser fallback, timing and render orchestration |
| `build_special_topic.py` | 80 KB / 1,693 lines | legacy coin special and evergreen tutorial |
| `broll_engine.py` | 78 KB | provider search, scoring, download, cache and manifest |
| `media/main_renderer.py` | 77 KB / 1,500 lines | Daily episode assembly, scenes, timing and audio |
| `script_writer.py` | 73 KB / 1,034 lines | daily/tutorial script generation and validation |

File count and repository size alone do not explain render duration. The primary cost is CPU/GPU work, browser/scene rendering, media encoding/decoding, semantic image scoring, TTS/provider latency and duplicated environment setup.

## Immediate runtime efficiency change

Daily and Mini Story previously repeated the same long shell block that checked Revideo packages, installed npm packages when missing, and ran `apt-get update/install nscd` during every production job. Those packages are already pinned and installed by `Dockerfile`, and the image build has a dedicated Revideo smoke test.

The production workflows now call `scripts/production_runtime_check.py --revideo` instead. It:
- verifies every pinned global package version;
- verifies Node can resolve the Revideo Vite plugin and its `mp4-wasm` dependency;
- verifies Node, Vite, TypeScript and nscd executables exist;
- fails fast on image drift instead of silently mutating the runtime during a multi-hour render.

This removes repeated package-manager network work from normal Daily/Mini Story runs while preserving the actual Revideo render smoke test. It does not change scene rendering, B-roll selection, narration, subtitles, mascot timing or audio mixing.

## Performance hotspots and measurement rules

Historical timings are not a current Revideo benchmark. The pre-Revideo Mini Story baseline recorded approximately 51.8 minutes of wall time for a 23:15 main video; stage counters included about 16:28 scene rendering, 14:21 avatar compositing, 12:41 browser capture, 7:51 B-roll and 1:09 OpenCLIP. These are overlapping/nested stage counters and must not be summed. They are useful only to identify expensive areas for fresh profiling.

Every new benchmark must record:
- commit SHA, workflow run, pipeline and input duration/scene count;
- wall-clock time and per-stage elapsed time (with explicit nested-vs-exclusive semantics);
- CPU and peak memory where available;
- number of rendered scenes, cache hits/misses, B-roll candidates/downloaded/accepted;
- renderer selected per scene (Revideo vs fallback), fallback reason and render retries;
- output duration, audio/video stream checks, black/stall/duplicate-frame audit, subtitle overflow and scene visual audit.

Do not claim a speedup from a smoke test or a different story length. Compare equivalent inputs or normalize by rendered scene count and output duration.

## Next modularization sequence

1. **Mini Story boundary extraction**: keep `build_minimal_story.py` as the compatibility CLI. The pure page transformation and layout-audit writer now live in `scripts/story_pages.py` with injected text/layout dependencies; NotebookLM page provenance and dialogue are preserved. Next extract story parsing/schema normalization, preflight/publish checks, thumbnail/metadata, and Shorts page selection into dedicated `scripts/story_*.py` modules. Move render orchestration only after explicit dependency injection is established; avoid moving globals blindly.
2. **Special Topic separation**: isolate the retained `MODE=coin_special` legacy route from evergreen tutorial. Preserve workflow inputs, output names, metadata and upload contract.
3. **Daily orchestration**: keep `build_and_upload.py` as the entry point; split market/research/script/scene/assembly/publish orchestration into a typed pipeline context. NotebookLM must remain optional and failures must degrade to grounded fallback research without blocking the episode.
4. **Renderer consolidation**: unify shared scene contracts across Daily, Mini Story and Tutorial. Revideo owns scene rendering; legacy Playwright capture remains a guarded fallback until equivalent full-frame, timing, B-roll, OCR/pixel and avatar/subtitle regression evidence exists.
5. **B-roll pipeline**: pure cross-pipeline visual/subtitle timeline normalization, diversity, effect coverage and narration alignment QA now live in `media/visual_timeline.py`; manifest serialization, output validation and attribution live in `media/broll_reporting.py`; `media/broll_policy.py` is the compatibility facade for provider retrieval and re-exports the legacy API. Next separate provider adapters, query generation, relevance scoring, asset cache and selection policy. Keep video > image > native visual fallback priority and preserve scene-specific relevance audits.
6. **Dependency and workflow profiles**: make the production image the single runtime source of truth. Keep CI/test dependencies separate. Avoid installing the same npm/apt packages in each job; keep optional NotebookLM SDK removal gated by an explicit feature-dependency contract.
7. **Dead-code/data cleanup**: remove only items proven unreferenced by Python imports, workflow paths, runtime asset manifests, documentation/website and user-authored research contracts. Keep valuable research, channel knowledge, mascot media, learning history and ledgers. Historical backups stay on the archive branch and are excluded from checkout/runtime.

## Acceptance gate before asking the owner to run Daily and Mini Story

- Python compile, import smoke and full offline unittest suite pass.
- Docker image build, Revideo package-resolution check and Revideo pixel/OCR smoke render pass.
- Daily, Mini Story and Special Topic workflow YAML and entrypoint contracts pass static tests.
- Mini Story preflight, transcript/scene limits, subtitle layout and publishability checks run before expensive full render where possible.
- NotebookLM configured/unconfigured/error paths are covered; no auth material is logged or committed.
- Revideo output is checked for silent scene clips, correct frame count, B-roll image/video paths, native layouts and charts; narration is mixed exactly once downstream.
- Existing mascot animation, common intro/outro, subtitle readability, visual variety, audio speed/sync and upload behavior remain unchanged.
- A complete automated render of both Daily and Mini Story in TEST_MODE has succeeded on the same candidate SHA. Only then should the owner be asked to perform the manual video review.

## Explicit non-goals

- Do not disable quality gates to make a run green.
- Do not silently skip NotebookLM or Revideo without a report.
- Do not change channel editorial policy, mascot personalities, narration length or video design as part of pure architecture extraction.
- Do not delete user-created research or source materials solely because they are not imported by Python.
