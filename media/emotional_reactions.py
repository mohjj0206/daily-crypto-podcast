"""情境式雙主持人驚訝反應：依字幕文字與 TTS 說話區間建立事件時間軸。"""

import json
import os
import re

from media.host_expressions import HOST_EXPRESSION_MAP, MISSING_EXPRESSIONS, expression_for

# 觸發規則 → 主持人表現情境（media/host_expressions.py 對照表）。
# 驚訝類用驚訝短片；重大風險用嚴肅情境（沒有專屬短片，只切說話／聆聽，
# 絕不套驚訝或得意）；判斷獲驗證用得意（只有貓有短片）。
SCENARIO_FOR_TRIGGER = {
    "market_drop": "surprised",
    "breakout_or_surge": "surprised",
    "unexpected_data": "surprised",
    "critical_risk": "serious_risk",
    "cat_nod_smug": "smug",
}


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
    ("critical_risk", re.compile(
        r"量子威脅|重大安全漏洞|嚴重安全漏洞|私鑰外洩|私鑰洩漏|協議遭攻擊|"
        r"共識攻擊|51%攻擊|大規模盜幣|智能合約被攻破|密碼學被破解|簽章破解|"
        r"重大資產損失|大規模資產被盜",
        re.IGNORECASE,
    )),
    ("cat_nod_smug", re.compile(
        r"果然|不出所料|如(?:我們)?預期|符合(?:先前)?預期|"
        r"正如(?:我們)?(?:先前|之前|預期|判斷)|"
        r"(?:判斷|預測|推論|分析)(?:獲得|得到|再次)?(?:驗證|印證|支持)|"
        r"(?:數據|結果|走勢)(?:證實|印證|驗證)|"
        r"(?:策略|布局|判斷)(?:奏效|成功|正確)|"
        r"(?:關鍵|核心)(?:原因|結論|邏輯|答案)|"
        r"(?:重點|關鍵)就在於|這正是(?:關鍵|原因|重點)|"
        r"答案很清楚|一語道破|說穿了|"
        r"\b(?:as expected|called it|proved our point)\b",
        re.IGNORECASE,
    )),
)

DEFAULT_REACTION_DURATION = 2.4
DEFAULT_COOLDOWN_SECONDS = 6.0



_NEGATION_OR_HYPOTHETICAL = re.compile(
    r"(?:並未|尚未|沒有|未曾|未見|未有)(?:出現|發生|出現過|看到)?$|"
    r"(?:不會|不再|避免|防止|是否|會否|假設|如果|若是|萬一|可能會|可能出現|尚不|並非|不|希望|期待|盼望|但願|試圖|打算|計畫|目標是)$"
)


def _matched_trigger_details(text):
    matched = []
    positions = []
    for name, pattern in REACTION_RULES:
        for match in pattern.finditer(text):
            prefix = text[max(0, match.start() - 8):match.start()]
            suffix = text[match.end():match.end() + 8]
            if _NEGATION_OR_HYPOTHETICAL.search(prefix):
                continue
            if name == "cat_nod_smug" and re.match(
                r"^\s*(?:沒有|未|不|並非|無法|未能|失敗|落空|不成立|不正確)",
                suffix,
            ):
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
    """將字幕情境映射至實際旁白時間軸，回傳驚訝與貓咪得意點頭反應。

    cat/dog 保留原有驚訝動畫規則；cat_nod_smug 是獨立的貓咪反應，
    只在判斷獲得驗證、關鍵推論明朗等肯定語境出現，且可在任一主持人
    播報時由貓咪作為聆聽反應。所有事件都會裁切在真實 TTS 發言區間內。
    """
    result = {"cat": [], "dog": [], "cat_nod_smug": []}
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
        nod_smug_match = "cat_nod_smug" in matched
        standard_matches = [name for name in matched if name != "cat_nod_smug"]
        nod_candidate_added = False

        for speaker_code, speaker_name in (("F", "cat"), ("M", "dog")):
            for speaker_start, speaker_end in (speaker_intervals or {}).get(speaker_code, []):
                overlap_start = max(start, float(speaker_start))
                overlap_end = min(end, float(speaker_end))
                if overlap_end - overlap_start <= 0.05:
                    continue

                if standard_matches:
                    reaction_start = max(
                        float(speaker_start), overlap_start,
                        min(overlap_end, trigger_time - 0.12),
                    )
                    reaction_end = min(
                        float(speaker_end),
                        max(overlap_end, reaction_start + float(reaction_duration)),
                    )
                    if reaction_end - reaction_start >= 0.35:
                        scenario = next(
                            (SCENARIO_FOR_TRIGGER[name] for name in standard_matches
                             if name in SCENARIO_FOR_TRIGGER),
                            "surprised",
                        )
                        candidates.append({
                            "speaker": speaker_name,
                            "start": reaction_start,
                            "end": reaction_end,
                            "triggers": standard_matches,
                            "scenario": scenario,
                            "expression": expression_for(scenario, speaker_name),
                            "text": text[:120],
                        })

                if nod_smug_match and not nod_candidate_added:
                    nod_start = max(
                        float(speaker_start), overlap_start,
                        min(overlap_end, trigger_time - 0.12),
                    )
                    nod_end = min(
                        float(speaker_end),
                        max(overlap_end, nod_start + 2.8),
                    )
                    if nod_end - nod_start >= 0.35:
                        candidates.append({
                            "speaker": "cat_nod_smug",
                            "start": nod_start,
                            "end": nod_end,
                            "triggers": ["cat_nod_smug"],
                            "scenario": "smug",
                            "expression": expression_for("smug", "cat"),
                            "text": text[:120],
                        })
                        nod_candidate_added = True
                break

    last_end = {"cat": -1e9, "dog": -1e9, "cat_nod_smug": -1e9}
    cooldowns = {
        "cat": float(cooldown_seconds),
        "dog": float(cooldown_seconds),
        "cat_nod_smug": max(12.0, float(cooldown_seconds)),
    }
    for event in sorted(candidates, key=lambda item: (item["start"], item["speaker"])):
        speaker = event["speaker"]
        if event["start"] < last_end[speaker] + cooldowns[speaker]:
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
    intervals = reaction_intervals or {"cat": [], "dog": [], "cat_nod_smug": []}
    report = {
        "schema_version": 2,
        "pipeline": str(pipeline),
        "reaction_count": sum(
            len(intervals.get(name, [])) for name in ("cat", "dog", "cat_nod_smug")
        ),
        "asset_availability": {
            "cat_shocked_react.mp4": os.path.isfile("cat_shocked_react.mp4"),
            "dog_shocked_react.mp4": os.path.isfile("dog_shocked_react.mp4"),
            "cat_think_nod_smug_ez.mp4": os.path.isfile("cat_think_nod_smug_ez.mp4"),
        },
        # 表情對照表（media/host_expressions.py）：哪些情境有專屬素材、缺哪些。
        "expression_map": {
            "scenarios": sorted(HOST_EXPRESSION_MAP),
            "missing_expressions": MISSING_EXPRESSIONS,
        },
        "reactions": {
            name: list(intervals.get(name, []))
            for name in ("cat", "dog", "cat_nod_smug")
        },
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return report
