"""Shared editorial beat planning for independently edited vertical Shorts."""
import re


def build_short_beats(hook, conflict, context, call_to_action, *, total_duration=45.0):
    """Build a hook -> conflict -> context -> CTA sequence without inventing facts."""
    candidates = [("hook", hook), ("conflict", conflict), ("context", context),
                  ("call_to_action", call_to_action)]
    beats, seen = [], set()
    for role, raw in candidates:
        text = re.sub(r"\s+", " ", str(raw or "")).strip()
        if not text:
            continue
        text = text[:54].rstrip("，。！？：；、 ")
        key = re.sub(r"[\W_]+", "", text.lower())
        if not key or key in seen:
            continue
        seen.add(key)
        beats.append({"role": role, "text": text})
    if not beats:
        return []
    duration = max(4.0, float(total_duration or 45.0))
    spacing = min(0.85, max(0.35, duration / max(8.0, len(beats) * 2.2)))
    for index, beat in enumerate(beats):
        beat["delay_seconds"] = round(min(duration * 0.55, index * spacing), 3)
    return beats
