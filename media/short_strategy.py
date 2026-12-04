"""Shared editorial beat planning for independently edited vertical Shorts."""
import re


def build_short_beats(hook, conflict, context, call_to_action, *, total_duration=45.0):
    """Build timed, non-overlapping visual beats for a short-form story."""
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
    slot = duration / len(beats)
    for index, beat in enumerate(beats):
        beat["start_seconds"] = round(index * slot, 3)
        beat["end_seconds"] = round(duration if index == len(beats) - 1 else (index + 1) * slot, 3)
        beat["delay_seconds"] = beat["start_seconds"]
    return beats
