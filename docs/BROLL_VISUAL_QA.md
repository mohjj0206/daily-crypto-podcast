# B-Roll Visual Relevance QA

## What is checked

Every candidate must pass two independent gates:

1. **Metadata relevance** — the clip's own title and tags must match the asset/entity, scene, and direction terms from the narration-derived search query.
2. **Visual relevance** — OpenCLIP ViT-B-32 (`laion2b_s34b_b79k`) compares three sampled frames (20%, 50%, 80% of the source clip) with the narration-derived query phrases.

A clip is selected only when the mean frame cosine similarity is at least **0.22** and at least two sampled frames score **0.20** or higher. These are screening thresholds, not a claim of human editorial approval. Scores and sampled-frame evidence are saved in the B-roll manifest and search audit.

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