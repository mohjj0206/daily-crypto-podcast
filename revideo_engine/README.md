# Revideo production scene engine

This is the shared motion-graphics renderer for Daily and Mini Story.

## Runtime

- Revideo 0.11.0 (`@revideo/core`, `@revideo/2d`, `@revideo/renderer`, `@revideo/vite-plugin`, `@revideo/ffmpeg`, `@revideo/ui`, `@revideo/telemetry`)
- Node.js 22, Vite 8.1.2, TypeScript 6.0.3
- Headless rendering through `renderVideo()`; no editor click or third-party API key
- Chromium is reused from the production Playwright installation
- Rendering telemetry is disabled with `DISABLE_TELEMETRY=true`

## Production data flow

`build_and_upload.py` / `build_minimal_story.py`
→ shared `media.story_capture.render_slide_video()`
→ `media.revideo_renderer.render_revideo_slide()`
→ `revideo_engine/src/scenes/episode.tsx`
→ per-scene MP4
→ existing FFmpeg narration, subtitles, mascots, intro/outro, audio mix and YouTube upload.

B-roll is copied into the local Vite public directory for the render and deleted afterward. When no B-roll is available, a matched NotebookLM Studio page or native data/diagram composition can be used. The scene layout is taken from the Visual Director output and rendered as an actual composition, not merely stored as metadata.

## Acceptance contract

The adapter rejects missing/unsupported visual assets, failed renders, wrong resolution and frame-count drift. It writes a `[REVIDEO]` record and a per-scene audit entry. The audit explicitly marks its occupancy measurement as a fixed geometry contract; it does not claim DOM pixel sampling. Renderer version is part of both Daily and Mini Story checkpoint keys, so clips made by the old Playwright renderer cannot silently bypass this engine. The container build workflow invokes the same `render_slide_video()` entrypoint used by Daily and Mini Story, performs real headless image and video-B-roll MP4 renders, checks audio/frame output, and uploads proof clips as PR artifacts. B-roll remains full-bleed with only a light editorial text overlay; native layouts use staggered, role-aware motion.

## Local smoke test

Inside the production container, after checking out the repository:

```bash
ln -s "$(npm root -g)" node_modules
python scripts/revideo_smoke_test.py
```
