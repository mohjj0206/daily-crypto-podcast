# Dynamic slide motion engine

A shared browser-side motion layer adds restrained, narration-synchronised movement
without introducing a paid service or another runtime dependency.

## Choreography
- Background footage/photos receive slow zoom or pan based on the storyboard motion hint.
- Metrics briefly scale into focus; chart rows enter in sequence and bars grow from
  their origin; SVG paths draw when the chart supplies vector paths.
- Timeline/process cards enter with staggered timing.
- Spoken reveal nodes receive a focus transition when the existing narration timeline
  marks them active.

## Synchronisation
Daily slides start motion immediately after the static poster is captured, at the
beginning of the recorded tail. Mini Story starts motion from the same
startRevealTimeline entry point as its spoken-point reveal.

## Guardrails
- Missing media, SVG, metrics or chart elements are optional and safely skipped.
- Reduced-motion preferences disable browser animation.
- Values are never rewritten or counted up, avoiding accidental changes to financial data.
- Existing Playwright/Chromium and FFmpeg rendering remain in place.
