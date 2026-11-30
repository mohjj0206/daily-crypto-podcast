"""情境式雙主持人驚訝反應：依字幕文字與 TTS 說話區間建立事件時間軸。"""

import json
import os
import re


REACTION_RULES = (
    ("market_drop", re.compile(
        r"暴跌|崩跌|急跌|重挫|大跌|閃崩|腰斬|跌破(?:關鍵|支撐|前低|重要)?|"
        r"暴雷|崩盤|爆倉|清算潮|大規模清算|巨額清算|瀑布式下跌|"
        r"\bcrash(?:ed)?\b|\bplunge\b|\bselloff\b|\bliquidation cascade\b", re.IGNORECASE
    )),
    ("breakout_or_surge", re.compile(
        r"突破(?:歷史)?(?:新高|高點)|突破前高|創(?:下)?(?:歷史)?新高|歷史新高|"
        r"刷新(?:歷史)?(?:新高|紀錄)|飆升|暴漲|急漲|噴出|暴增|激增|天量|巨額|"
        r"\ball[- ]time high\b|\bnew high\b|\bbreakout\b|\bsurge\b|\bskyrocket\b", re.IGNORECASE
    )),
    ("unexpected_data", re.compile(
        r"驚人(?:數據|增幅|紀錄|發現)?|令人驚訝|令人震驚|出乎意料|沒想到|難以置信|"
        r"超出預期|遠超預期|大幅超預期|意外(?:暴增|下滑|轉向|發生)?|罕見|破紀錄|創紀錄|"
        r"史上(?:最高|最低|最大|首次)|前所未見|"
        r"\bunexpected\b|\brecord[- ]breaking\b|\bsurprise\b",
        re.IGNORECASE,
    )),
)

DEFAULT_REACTION_DURATION = 2.4
DEFAULT_COOLDOWN_SECONDS = 6.0



_NEGATION_OR_HYPOTHETICAL = re.compile(
    r"(?:並未|尚未|沒有|未曾|未見|未有)(?:出現|發生|出現過|看到)?$|"
    r"(?:不會|不再|避免|防止|是否|會否|假設|如果|若是|萬一|可能會|可能出現|尚不|並非)$"
)


def _matched_trigger_details(text):
    matched = []
    positions = []
    for name, pattern in REACTION_RULES:
        for match in pattern.finditer(text):
            prefix = text[max(0, match.start() - 8):match.start()]
            if _NEGATION_OR_HYPOTHETICAL.search(prefix):
                continue
            matched.append(name)
            positions.append(match.start())
            break
    return matched, min(positions) if positions else None


def _event_fields(event):
    if isinstance(event, dict):
        start = event.get("start_seconds", event.get("start", 0))
        end = event.get("end_seconds", event.get("end", 0))
        text = event.get("text", event.get("spoken_text", ""))
    elif isinstance(event, (tuple, list)) and len(event) >= 3:
        start, end, text = event[0], event[1], event[2]
    else:
        return None
    try:
        start, end = float(start), float(end)
    except (TypeError, ValueError):
        return None
    text = str(text or "").strip()
    if end <= start or not text:
        return None
    return start, end, text


def build_reaction_intervals(
    subtitle_events,
    speaker_intervals,
    *,
    reaction_duration=DEFAULT_REACTION_DURATION,
    cooldown_seconds=DEFAULT_COOLDOWN_SECONDS,
):
    """將命中關鍵情境的字幕映射到當下發言主持人，回傳 cat/dog 時間區間。

    反應只會在該主持人的真實 TTS 發言區間內播放；相鄰命中會受冷卻時間
    限制，避免每一句都切換，並且不會延伸到另一位主持人的台詞。
    """
    result = {"cat": [], "dog": []}
    candidates = []
    for event in subtitle_events or []:
        fields = _event_fields(event)
        if not fields:
            continue
        start, end, text = fields
        matched, trigger_position = _matched_trigger_details(text)
        if not matched or trigger_position is None:
            continue
        trigger_time = start + (end - start) * min(1.0, trigger_position / max(1, len(text)))
        for speaker_code, speaker_name in (("F", "cat"), ("M", "dog")):
            for speaker_start, speaker_end in (speaker_intervals or {}).get(speaker_code, []):
                overlap_start = max(start, float(speaker_start))
                overlap_end = min(end, float(speaker_end))
                if overlap_end - overlap_start <= 0.05:
                    continue
                reaction_start = max(
                    float(speaker_start), overlap_start,
                    min(overlap_end, trigger_time - 0.12),
                )
                reaction_end = min(
                    float(speaker_end),
                    max(overlap_end, reaction_start + float(reaction_duration)),
                )
                if reaction_end - reaction_start >= 0.35:
                    candidates.append({
                        "speaker": speaker_name,
                        "start": reaction_start,
                        "end": reaction_end,
                        "triggers": matched,
                        "text": text[:120],
                    })
                break

    last_end = {"cat": -1e9, "dog": -1e9}
    for event in sorted(candidates, key=lambda item: (item["start"], item["speaker"])):
        speaker = event["speaker"]
        if event["start"] < last_end[speaker] + float(cooldown_seconds):
            continue
        if result[speaker] and event["start"] <= result[speaker][-1]["end"]:
            result[speaker][-1]["end"] = max(result[speaker][-1]["end"], event["end"])
            result[speaker][-1]["triggers"] = sorted(
                set(result[speaker][-1]["triggers"] + event["triggers"])
            )
            last_end[speaker] = result[speaker][-1]["end"]
            continue
        result[speaker].append(event)
        last_end[speaker] = event["end"]

    for speaker in result:
        for event in result[speaker]:
            event["start"] = round(event["start"], 3)
            event["end"] = round(event["end"], 3)
    return result


def write_reaction_report(path, pipeline, reaction_intervals):
    """Persist the exact scheduled mascot reactions and whether source clips exist."""
    intervals = reaction_intervals or {"cat": [], "dog": []}
    report = {
        "schema_version": 1,
        "pipeline": str(pipeline),
        "reaction_count": sum(len(intervals.get(name, [])) for name in ("cat", "dog")),
        "asset_availability": {
            "cat_shocked_react.mp4": os.path.isfile("cat_shocked_react.mp4"),
            "dog_shocked_react.mp4": os.path.isfile("dog_shocked_react.mp4"),
        },
        "reactions": {
            name: list(intervals.get(name, [])) for name in ("cat", "dog")
        },
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return report
