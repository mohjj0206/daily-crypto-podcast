# Mini Story ChatGPT Pre-production Package

Mini Story production consumes two coordinated files prepared before GitHub Actions:

- `CHATGPT.TXT`: the complete research source and/or authored two-host transcript.
- `CHATGPT_MINI_STORY.json`: the complete, production-ready storyboard and narration authored by ChatGPT.

The GitHub Actions workflow does not call Gemini, OpenRouter, or Copilot to write, condense, expand, repair, or regenerate Mini Story narration. If a package is missing, stale, incomplete, or outside the configured narration budget, production stops before TTS/rendering.

## Source binding

The JSON package must bind to the exact bytes of `CHATGPT.TXT`:

```bash
sha256sum CHATGPT.TXT
```

Use the 64-character lowercase SHA-256 digest in `source.sha256`. Any edit to the TXT requires regenerating the JSON package. The workflow validates the source hash, file name, schema version, chapter ownership, dialogue roles, chapter coverage, narration length, and normalized slide count.

## Channel stance and host persona

Before writing the preproduction package, read both root-level `CHANNEL_STANCE.md` and `HOST_PERSONA_BIBLE.md`.

- A Bitcoin-led episode must naturally express the channel's support for Bitcoin's long-term development and long-term holding perspective at least once in the spoken narration.
- Do not force the stance into unrelated topics. Separate conviction from fact and price forecasts; never guarantee returns, a quick resolution to a crisis, or a new all-time high by a specific date.
- Acknowledge genuine risks, counterarguments, engineering status and unknowns. Do not downplay quantum or other security threats.
- Never disclose the channel owner's personal holdings, cost basis or trading records.
- The persona bible defines how 以太喵 and 比特汪 ask, challenge, react, joke and express emotion. Their personalities must be audible in dialogue, not merely in their names or catchphrases.

The production validator checks Bitcoin-focused story packages for a natural long-term channel position before TTS and rendering. A missing stance is a preproduction error, not something to patch after rendering.

## Required package shape

```json
{
  "schema_version": 1,
  "prepared_by": "ChatGPT",
  "prepared_at": "2026-12-03T10:00:00+08:00",
  "source": {
    "file": "CHATGPT.TXT",
    "sha256": "REPLACE_WITH_SHA256_OF_CHATGPT.TXT"
  },
  "story": {
    "topic_title": "Episode title",
    "topic_summary": "Editorial summary",
    "broll_keywords": "bitcoin research documentary",
    "yt_title": "YouTube title",
    "opening": [{"role": "男", "text": "Opening narration"}],
    "closing_title": "Conclusion",
    "closing": [{"role": "女", "text": "Closing narration"}],
    "slides": [
      {
        "big": "Slide headline",
        "lines": ["Visual point one", "Visual point two"],
        "layout": "evidence",
        "flow_steps": [],
        "metrics": [],
        "chart": null,
        "visual_type": "broll",
        "composition": "full_bleed",
        "visual_query": "specific English visual search terms",
        "visual_prompt": "Documentary visual direction",
        "motion": "slow_zoom_in",
        "overlay_text": "Optional supporting phrase",
        "emphasis_words": ["Key phrase"],
        "source_sections": ["Exact original chapter heading"],
        "dialogue": [
          {"role": "男", "text": "Complete spoken narration"},
          {"role": "女", "text": "Counterpoint or explanation"}
        ]
      }
    ]
  }
}
```

## Editorial and validation requirements

1. Preserve all material facts, dates, units, baselines, causal reasoning, counterarguments, caveats, and risk disclosures from the source. Do not invent numbers or citations.
2. Every slide must belong to exactly one original chapter. The chapter title must match the source heading exactly.
3. Every source chapter must have at least one slide with substantive narration.
4. Dialogue roles are exactly `男` or `女`; every dialogue item has non-empty `text`.
5. Use `full_bleed` as the default composition: real footage/photos fill the upper 80% and remain visible for the entire narration scene. Do not use decorative side panels or opaque rounded cards. Use `split_panel` only for a genuine two-sided comparison. Provide specific B-roll search terms, camera motion, and concise overlay copy. Do not fabricate chart data; use `chart: null` when the source does not support a chart.
6. Keep the complete episode within the configured Mini Story narration budget. The workflow does not repair or shorten an overlength package.
7. Recompute the source SHA-256 and update both files together after every source edit.

## Channel stance and editorial identity

Before writing or adapting a Mini Story, read the root-level `CHANNEL_STANCE.md`. It defines the shared channel position for Daily, Mini Story and Special Topic. When the episode materially concerns Bitcoin's long-term value, bear markets, major crises, security threats or long-term holding, naturally express the channel's support for Bitcoin's long-term development (usually once, at most twice in a long-form episode). Do not force slogans into unrelated topics. Distinguish conviction from fact or price prediction: never guarantee returns, a quick resolution to a crisis, or a new all-time high by a specific date. Preserve evidence, counterarguments and unknowns. Never disclose the channel owner's personal holdings or trading details.

## Host identity, jokes, and banter

Mini Story is hosted by the same two mascots as Daily:

- 男 = 比特汪: energetic, curious, sometimes eager to jump to a conclusion; the other host can rein him in.
- 女 = 以太喵: analytical, skeptical, sharp, and able to tease 比特汪 while keeping the facts precise.

Before preparing the TXT/JSON pair, read `knowledge_base/host_catchphrases.json` and use it as a voice/style reference. Every episode must contain 3–5 topic-specific mascot humor/cold-joke moments, including at least two genuine back-and-forth exchanges between the hosts. Adapt the joke to the current technical or market topic instead of copying a fixed catchphrase each time.

These lines must be real spoken narration in `CHATGPT.TXT` and must also appear in `story.opening`, `story.slides[].dialogue`, or `story.closing` in the JSON. Do not hide them in visual copy, metadata, or editorial notes. Place jokes only where the emotional context supports them; keep security incidents, serious risk disclosures, and factual corrections serious. Humor must never distort facts, figures, sources, risk levels, or conclusions, and must never mock victims or viewers' losses.

The package validator requires at least three identifiable mascot-voiced dialogue moments and one adjacent two-host banter exchange. The production artifact records the actual spoken lines in `story_editorial_audit.json`; an empty audit is not a successful mascot review.

## Workflow behavior

- Valid package: normalize and render using the shared ProductionCore.
- Missing package: a complete transcript may use the existing deterministic transcript-to-slide planner only when it is already within the narration target. Otherwise stop with a clear error.
- Non-transcript research notes, oversized transcripts, stale hashes, missing chapters, malformed JSON, or invalid dialogue: stop before TTS.
- Runtime text-generation API secrets are intentionally not passed to the Mini Story job.
