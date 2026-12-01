# B-Roll Visual Relevance QA

## Search and candidate pipeline (v2)

Every narration/storyboard request is converted into up to six short, concrete Pixabay queries before search. Long abstract sentences are mapped to concrete stock-footage scene families, now including corporate finance documents, debt/collateral and lending, liquidity/cash flow, ETFs and institutional investment, energy/fusion, regulation/filings, mergers, cybersecurity, trading screens, and digital payments. A short explicit query is retained for precision; generated scene alternatives improve recall.

Metadata screening now matches scene concepts and synonyms rather than requiring a crypto ticker to appear in stock-footage tags. A Bitcoin story may therefore use a relevant trader, chart, central-bank, or server-room scene. This is only a candidate pre-filter: OpenCLIP still has to validate sampled frames, and unrelated scenes remain rejected.

The search audit records the plan and the number of searches, candidates, metadata rejections, visual screens, visual acceptances/rejections, downloads that failed, and selected assets. This makes it possible to distinguish no provider results from strict metadata filtering, failed downloads, and visual mismatches.

## What is checked

Every candidate must pass two independent gates:

1. **Metadata relevance** — the clip's own title and tags must match either a scene concept or multiple meaningful topic words from the narration-derived search query. Exact crypto tickers are a bonus, not a requirement; clearly opposite market direction is still rejected.
2. **Visual relevance** — OpenCLIP ViT-B-32 (`laion2b_s34b_b79k`) compares three sampled frames (20%, 50%, 80% of the source clip) with the narration-derived query phrases.

A clip is selected only when the mean frame cosine similarity is at least **0.205** and at least two sampled frames score **0.18** or higher. These are screening thresholds, not a claim of human editorial approval. Scores and sampled-frame evidence are saved in the B-roll manifest and search audit.

## Fail-closed behavior

If the visual model is unavailable, frame extraction fails, or a clip falls below the visual threshold, that clip is rejected. The render pipeline uses its native topic graphics/motion background instead of filling the timeline with unrelated stock footage.

The visual model is open source and runs locally on the GitHub Actions CPU runner. Its weights are cached by Actions; no paid image/video API is called.

## Audit fields

Each search audit records:
- exact search query and provider;
- candidate ID, title, tags, and source page;
- metadata relevance score and rejection reason;
- CLIP model name, mean similarity, each sampled frame score, and acceptance result;
- whether the candidate was selected or rejected.

Daily output: `daily_broll_audit.json` and `daily_broll_manifest.json`.
Mini Story output: `story_broll_manifest.json`.
Special-topic output: `topic_broll_manifest.json`.

## Important limitation

CLIP checks sampled still frames, not every frame or the full narrative. A clip can still contain a relevant opening frame and unrelated later footage. Keep clips short (about four seconds), and review the generated audit and preview. Future improvements can add more frame samples or a stronger local video model if the CPU/runtime budget permits.

## Final rendered-output audit

The output-validation stage now samples one midpoint frame from up to 12 Pixabay-backed visual segments in the final encoded MP4 and scores each frame against that segment's own narration-derived visual query using the same local OpenCLIP image scorer and 0.205 threshold. Results are stored under each output's `rendered_scene_relevance_qa` manifest entry with accepted/rejected/unavailable counts and per-scene evidence.

This is a post-render spot check, not a claim that every frame or every word of narration has been semantically verified. Native chart fallbacks are not sent through stock-footage relevance scoring. Missing OpenCLIP/runtime support is reported as unavailable and never blocks a valid render; a measured mismatch is a QA warning for review, not an automatic publish failure.

The rendered-frame sampler also records the longest consecutive near-identical frame run. Warning thresholds remain format-specific: 4.5 seconds for Shorts and 24 seconds for long-form. These are diagnostic flags, not universal editorial cut rules.
