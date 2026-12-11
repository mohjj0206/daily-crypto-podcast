"""Shared editorial beat planning for independently edited vertical Shorts."""
import re


# 成片目標約 60 秒：重點摘要、最後 10 秒引導看正片，再接 3 秒無聲品牌片尾。
SHORT_TARGET_SECONDS = 60.0
SHORT_CTA_SECONDS = 10.0
SHORT_BRAND_OUTRO_SECONDS = 3.0


def short_highlight_budget(
    target_seconds=SHORT_TARGET_SECONDS,
    cta_seconds=SHORT_CTA_SECONDS,
    outro_seconds=SHORT_BRAND_OUTRO_SECONDS,
):
    """重點摘要可用的口播秒數。最後 10 秒與品牌片尾不佔這段預算。"""
    return max(12.0, float(target_seconds) - float(cta_seconds) - float(outro_seconds))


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

def build_short_beats(hook, conflict, context, call_to_action, *, total_duration=60.0, cta_seconds=10.0):
    """Build timed, non-overlapping visual beats for a short-form story.

    一分鐘左右的成片，最後約 10 秒固定留給引導觀眾看正片。
    短於 16 秒的測試片段仍平均分配，避免引導卡吃掉整個鉤子。
    """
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
    duration = max(4.0, float(total_duration or 60.0))
    use_fixed_cta = (
        beats[-1]["role"] == "call_to_action"
        and len(beats) > 1
        and duration >= 16.0
    )
    if use_fixed_cta:
        minimum_body = 4.0 * (len(beats) - 1)
        cta_len = min(float(cta_seconds), max(4.0, duration - minimum_body))
        body = duration - cta_len
        slot = body / (len(beats) - 1)
        for index, beat in enumerate(beats[:-1]):
            beat["start_seconds"] = round(index * slot, 3)
            beat["end_seconds"] = round((index + 1) * slot, 3)
            beat["delay_seconds"] = beat["start_seconds"]
        beats[-1]["start_seconds"] = round(body, 3)
        beats[-1]["end_seconds"] = round(duration, 3)
        beats[-1]["delay_seconds"] = beats[-1]["start_seconds"]
        return beats
    slot = duration / len(beats)
    for index, beat in enumerate(beats):
        beat["start_seconds"] = round(index * slot, 3)
        beat["end_seconds"] = round(duration if index == len(beats) - 1 else (index + 1) * slot, 3)
        beat["delay_seconds"] = beat["start_seconds"]
    return beats
