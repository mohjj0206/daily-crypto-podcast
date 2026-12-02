# B-Roll Engine and Production Self-Learning

## Visual fallback contract

Every narration interval must have a visual source. The selection order is:

1. Relevant video that passes metadata and OpenCLIP frame screening.
2. A real photo that passes OpenCLIP image screening, animated with a camera move.
3. The native presentation: slide text, data, chart, or process graphic.

The engine must never substitute unrelated stock footage simply to avoid a native slide. Partial video coverage is followed by a verified photo and then native motion.

## Search and visual-screening improvements

- Video and photo query attempts, candidate counts, visual rejections, and selected assets are written to the B-Roll audit manifest.
- CLIP text embeddings are cached per phrase set in the current process.
- Three sample frames are decoded through one FFmpeg process instead of launching one process per frame.
- Visual screening results are stored with each media-library record, keyed by model ID and normalized query. Later episodes can reuse an identical screening result instead of decoding and scoring the same asset again.
- Normalized B-Roll segments, photo reels, and native fallback clips use the same H.264/yuv420p/24fps output contract. Their concat stage uses stream copy rather than encoding the same footage a second time.

## Cross-production learning loop

Each production run contributes evidence from two sources:

- *_broll_audit.json / *_broll_manifest.json: search attempts, candidates, selected video/photo assets, and visual rejection events.
- production_qa_report.json: final rendered-scene relevance rejections and other post-render QA findings.

media.broll_learning.update_policy() upserts one run by (run_id, pipeline), so success/failure diagnostics can safely ingest the same run more than once. It stores a bounded history of 100 runs and derives per-query performance:

- search attempts and candidate counts;
- whether a query produced selected assets in that run;
- visual-screening rejections;
- post-render scene-relevance rejections (kept separate from screening rejections to avoid double counting);
- rejection rate uses the search candidate count as its denominator because rejected candidates are already included in that count;
- a bounded Bayesian success estimate with an exploration allowance.

The next episode's B-Roll engine ranks proven phrases earlier, demotes repeatedly unproductive or visually rejected phrases, and keeps unseen phrases eligible for exploration. This is a controlled policy update, not an uncontrolled code rewrite. It does not change CLIP thresholds, publishing rules, or source code automatically.

Schema v1 learning history is migrated to v2 on the next policy update: the duplicated legacy post-render rejection count is removed from the screening counter while the distinct post-render evidence is retained.

The persistent files are:

- assets/broll_history.json: recent asset reuse and per-query episode feedback.
- assets/broll_learning_policy.json: bounded cross-run search performance and adaptive ranking policy.
- assets/production_learning_history.json: production QA findings and recurring issue history.

All three primary video workflows commit these small JSON learning records after failure diagnostics. Actions Cache is retained as a recovery/restore layer, not the only source of truth. Test-mode runs do not write production learning data.

## Root-cause performance telemetry

The B-Roll elapsed budget measures time only while decorated B-Roll operations are executing. RSS collection, script generation, TTS, slide recording, final mux, and upload time cannot consume that budget.

production_stage_timings.jsonl records:

- B-Roll engine operation time;
- TTS synthesis;
- slide browser capture;
- per-slide FFmpeg encode;
- audio concat and mix;
- base-video concat;
- final avatar/subtitle mux;
- total main-render time.

The slide and final mux encoders use x264 veryfast rather than medium at the same CRF setting. This keeps the quality target constant while trading a larger output file for less CPU time. Actual duration changes must be measured from the next production run; this change does not claim a measured speedup before that run.

## Safety

- The visual fallback chain always returns to native presentation content when no relevant stock asset passes screening.
- The learning system only reorders queries based on evidence. It does not relax visual acceptance thresholds.
- Per-step timeouts and budgets remain circuit breakers, not the primary performance strategy.
- Stage telemetry is advisory and must never make an otherwise valid render fail.
