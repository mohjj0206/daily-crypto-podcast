# Mini Story Editorial Slide System

## Goal

Mini Story is a narrated research programme with a presentation layer, not a transcript pasted over B-roll. The pipeline therefore keeps narration and visual planning separate while preserving the existing TTS, subtitle, B-roll, capture, FFmpeg, and publishing interfaces.

## Data contract

A normalized slide exposes two independent layers:

- narration / legacy dialogue: the complete speaker-labelled spoken content. TTS and subtitle timing continue to use dialogue.
- slide_points / legacy lines: short, source-grounded visual anchors.
- visual_data: validated layout, flow steps, metrics, chart, visual type, composition, and visual search/prompt fields.
- chapter_title: persistent chapter context.
- slide_type: editorial intent such as comparison, process_flow, timeline_steps, evidence, metrics, data, or quote.

The legacy top-level fields remain present so existing page assembly and capture callers remain compatible.

## Verbatim transcript planning

build_transcript_story_data() does not call an AI provider and does not rewrite narration. It splits long speaker paragraphs at sentence boundaries into shorter visual beats, then calls scripts.slide_planner.plan_transcript_slide().

The planner:
- extracts at most three short visual phrases from the corresponding narration;
- uses the source chapter title as the first page's context and a local phrase as continuation-page headlines;
- identifies comparison, ordered process, timeline, evidence, or quote intent from explicit language cues;
- never invents chart points, KPI values, dates, or evidence;
- leaves uncertain visual queries empty so the existing B-roll query fallback can supply them.

This is deliberately a deterministic baseline. It improves the authored-transcript path without consuming Gemini/OpenRouter quota. It is not a substitute for human editorial review of financial claims.

## Rendering and synchronization

media.story_slides now uses one compact stylesheet rather than conflicting layers of later overrides. The slide content is a readable editorial card with a reserved lower safe area for subtitles and speaker avatars. Comparison, process, timeline, evidence, data, and metrics layouts have distinct compositions.

The reveal controller starts only when the capture pipeline calls window.startRevealTimeline. Visual points accumulate as narration advances. KPI cards and chart panels use the same reveal timestamps. In story mode, the shared motion engine no longer pre-animates all metric cards and chart rows at page start; it animates them when their reveal class is applied.

## Two-host identity and editorial banter

Mini Story uses the same hosts as Daily: 男 is 比特汪 and 女 is 以太喵. The prebuilt narration must preserve their recognizable personalities rather than becoming a neutral two-voice audiobook. Each episode includes 3–5 context-specific cold-joke or mascot-banter moments, with at least two genuine back-and-forth exchanges. The lines belong in dialogue and must be spoken; visual-only jokes do not count. The shared catchphrase bank in `knowledge_base/host_catchphrases.json` is a style reference, not a list to copy mechanically. Serious risk disclosures remain serious.

## Safety and compatibility

- Narration remains the source of truth and is not shortened by the visual planner.
- No chart or KPI is fabricated to fill empty space.
- If a requested data layout has no validated chart/metrics, the renderer falls back to an evidence/quote composition instead of showing an empty chart column.
- Existing build_minimal_story.py, render_slide_video, NarrationTimeline, subtitle generation, B-roll handling, and publisher interfaces remain unchanged.
- The change is limited to Mini Story's transcript storyboard, normalized slide metadata, renderer, and story-mode motion timing.

## Validation

The regression tests cover deterministic layout classification, verbatim narration preservation, normalized narration/visual-data separation, restored card surfaces, cumulative reveals, and deferred story-mode motion. CI success verifies code and tests; a production Mini Story render is still required to judge actual visual quality and capture performance.
