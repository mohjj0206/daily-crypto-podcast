"""Shared editorial beat planning for independently edited vertical Shorts."""
import re



def ensure_short_channel_stance(script, bitcoin_topic):
    """Ensure Bitcoin-led Shorts express the channel's long-term position without price promises."""
    text = str(script or "").strip()
    if not bitcoin_topic:
        return text
    stance_pattern = (
        r"長期相信比特幣|支持比特幣.{0,12}長期|比特幣.{0,12}(長期價值|長期發展)|"
        r"長期持有.{0,10}比特幣|比特幣.{0,10}長期持有|"
        r"頻道.{0,8}支持比特幣.{0,8}長期"
    )
    if re.search(stance_pattern, text):
        return text
    line = "男：本汪支持比特幣長期發展，也鼓勵理性長期持有；風險仍要看證據。"
    return (text + "\n" + line).strip() if text else line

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
