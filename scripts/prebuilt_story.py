"""Load and validate the ChatGPT-authored Mini Story preproduction package.

The production runner intentionally performs no generative script editing. The
preproduction JSON is bound to the exact CHATGPT.TXT bytes by SHA-256.
"""
import hashlib
import json
import os
import re


PREBUILT_FILENAME = "CHATGPT_MINI_STORY.json"
SCHEMA_VERSION = 1


def source_sha256(source_path):
    with open(source_path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _spoken_chars(story):
    total = 0
    for part in story.get("opening") or []:
        if isinstance(part, dict):
            total += len(str(part.get("text") or ""))
    for slide in story.get("slides") or []:
        for part in slide.get("dialogue") or []:
            total += len(str((part or {}).get("text") or ""))
    for part in story.get("closing") or []:
        if isinstance(part, dict):
            total += len(str(part.get("text") or ""))
    return total

def _channel_stance_audit(story):
    """Require a natural long-term Bitcoin position when Bitcoin is the episode's subject."""
    topic = " ".join(
        str(story.get(key) or "")
        for key in ("topic_title", "topic_summary", "yt_title")
    )
    relevant = bool(re.search(r"比特幣|比特币|Bitcoin|\bBTC\b", topic, re.I))
    spoken = []
    for section in ("opening", "closing"):
        spoken.extend(
            str(item.get("text") or "")
            for item in (story.get(section) or [])
            if isinstance(item, dict)
        )
    for slide in (story.get("slides") or []):
        spoken.extend(
            str(item.get("text") or "")
            for item in (slide.get("dialogue") or [])
            if isinstance(item, dict)
        )
    script = "\n".join(spoken)
    stance_present = bool(re.search(
        r"長期相信比特幣|支持比特幣.{0,12}長期|比特幣.{0,12}(長期價值|長期發展|值得長期)|"
        r"長期持有.{0,10}比特幣|比特幣.{0,10}長期持有|不因短期.{0,12}(放棄|否定)|"
        r"短期.{0,12}不代表.{0,12}長期",
        script,
    ))
    return {
        "channel_stance_required": relevant,
        "channel_stance_present": stance_present if relevant else None,
    }


def validate_channel_stance(story):
    """Raise before rendering when a Bitcoin-led Mini Story omits the channel's position."""
    metrics = _channel_stance_audit(story)
    if metrics["channel_stance_required"] and not metrics["channel_stance_present"]:
        raise ValueError(
            "本集主題以比特幣為核心，但預製片沒有自然表達頻道支持比特幣長期價值與長期持有的立場；"
            "請在相關論述中補上一段有證據、有風險界線的頻道觀點，不要寫成保證價格或獲利。"
        )
    return metrics


MASCOT_MARKER_RE = re.compile(
    r"以太喵|比特汪|本喵|本汪|喵|汪|罐罐|貓爪|猫爪|狗耳朵|尾巴|逗貓棒|肉泥"
)


def _dialogue_entry(item):
    if isinstance(item, dict):
        return (
            str(item.get("role") or ""),
            str(item.get("text") or ""),
            str(item.get("mascot_cue") or "").strip().lower(),
            str(item.get("interaction_id") or "").strip(),
        )
    if isinstance(item, (list, tuple)) and len(item) >= 2:
        return str(item[0] or ""), str(item[1] or ""), "", ""
    return "", "", "", ""


def _mascot_banter_metrics(story):
    """Count mascot moments and validate explicitly tagged two-host exchanges."""
    stored = (story or {}).get("_mascot_metrics")
    if isinstance(stored, dict) and "mascot_moment_count" in stored:
        return dict(stored)
    groups = [story.get("opening") or []]
    groups.extend(
        slide.get("dialogue") or []
        for slide in (story.get("slides") or [])
        if isinstance(slide, dict)
    )
    groups.append(story.get("closing") or [])

    moments = []
    exchanges = 0
    structured_moments = 0
    structured_exchanges = 0
    expected_cue = {"男": "dog", "女": "cat"}
    for group_index, group in enumerate(groups):
        entries = [_dialogue_entry(item) for item in group]
        structured = [
            cue in {"cat", "dog"} and cue == expected_cue.get(role)
            for role, _spoken, cue, _interaction_id in entries
        ]
        marked = [
            bool(MASCOT_MARKER_RE.search(spoken)) or structured[index]
            for index, (_role, spoken, _cue, _interaction_id) in enumerate(entries)
        ]
        structured_moments += sum(structured)
        for line_index, ((role, spoken, cue, interaction_id), has_marker) in enumerate(zip(entries, marked)):
            if has_marker:
                moments.append({
                    "group_index": group_index,
                    "line_index": line_index,
                    "role": role,
                    "mascot_cue": cue or None,
                    "interaction_id": interaction_id or None,
                    "structured": structured[line_index],
                    "text": spoken[:120],
                })
        for index in range(len(entries) - 1):
            first_role, _first_text, first_cue, first_id = entries[index]
            second_role, _second_text, second_cue, second_id = entries[index + 1]
            if (
                first_role not in ("男", "女")
                or second_role not in ("男", "女")
                or first_role == second_role
            ):
                continue
            if structured[index] and structured[index + 1]:
                if first_id and first_id == second_id and first_cue != second_cue:
                    exchanges += 1
                    structured_exchanges += 1
            elif marked[index] and marked[index + 1]:
                # Legacy scripts remain supported, but when structured cues are
                # present their interaction_id must match; no marker fallback
                # may silently override a mismatched structured pair.
                if not first_cue and not second_cue:
                    exchanges += 1
    return {
        "mascot_moment_count": len(moments),
        "banter_exchange_count": exchanges,
        "structured_mascot_moment_count": structured_moments,
        "structured_banter_exchange_count": structured_exchanges,
        "mascot_banter_lines": moments,
    }


def load_prebuilt_story(
    material,
    source_path,
    prebuilt_path,
    prices,
    required_sections,
    target_min_chars,
    target_max_chars,
    normalizer,
):
    """Validate provenance, chapter ownership, dialogue and length before normalization."""
    if not os.path.isfile(prebuilt_path):
        raise FileNotFoundError(
            f"找不到 Mini Story 預製片檔案：{prebuilt_path}"
        )
    try:
        with open(prebuilt_path, "r", encoding="utf-8-sig") as handle:
            package = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Mini Story 預製片 JSON 無法讀取：{error}") from error

    if not isinstance(package, dict):
        raise ValueError("預製片 JSON 根節點必須是物件")
    if package.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            f"預製片 schema_version 必須為 {SCHEMA_VERSION}，"
            f"目前為 {package.get('schema_version')!r}"
        )
    source = package.get("source") or {}
    if not isinstance(source, dict):
        raise ValueError("預製片缺少 source 來源資訊")
    expected_hash = source_sha256(source_path)
    declared_hash = str(source.get("sha256") or "").strip().lower()
    if declared_hash != expected_hash:
        raise ValueError(
            "CHATGPT_MINI_STORY.json 與 CHATGPT.TXT 版本不一致："
            f"JSON SHA-256={declared_hash or '(missing)'}；"
            f"目前原稿 SHA-256={expected_hash}。請同步更新兩份檔案。"
        )
    declared_file = str(source.get("file") or "").strip()
    if declared_file and declared_file != os.path.basename(source_path):
        raise ValueError(
            f"預製片來源檔名不符：預期 {os.path.basename(source_path)}，"
            f"JSON 宣告 {declared_file}"
        )

    story = package.get("story")
    if not isinstance(story, dict):
        raise ValueError("預製片 JSON 缺少 story 物件")
    for section_name in ("opening", "closing"):
        for index, line in enumerate(story.get(section_name) or [], 1):
            if (
                not isinstance(line, dict)
                or line.get("role") not in ("男", "女")
                or not str(line.get("text") or "").strip()
            ):
                raise ValueError(
                    f"預製片 {section_name}[{index}] 必須有有效角色與非空文字"
                )

    slides = story.get("slides")
    if not isinstance(slides, list) or not slides:
        raise ValueError("預製片 story.slides 必須是非空陣列")

    required = [str(item).strip() for item in (required_sections or []) if str(item).strip()]
    if not required:
        raise ValueError("CHATGPT.TXT 沒有可驗證的主要章節，拒絕使用預製片")
    seen = set()
    for index, slide in enumerate(slides, 1):
        if not isinstance(slide, dict):
            raise ValueError(f"第 {index} 張分鏡不是 JSON 物件")
        tags = slide.get("source_sections") or []
        if not isinstance(tags, list) or len(tags) != 1:
            raise ValueError(
                f"第 {index} 張分鏡必須且只能歸屬一個 source_sections 章節"
            )
        title = str(tags[0]).strip()
        if title not in required:
            raise ValueError(f"第 {index} 張分鏡標記了原稿不存在的章節：{title}")
        dialogue = slide.get("dialogue") or []
        if not isinstance(dialogue, list) or not dialogue:
            raise ValueError(f"第 {index} 張分鏡沒有 dialogue 口播")
        for line in dialogue:
            if not isinstance(line, dict) or not str(line.get("text") or "").strip():
                raise ValueError(f"第 {index} 張分鏡含有空白或格式錯誤的 dialogue")
            if line.get("role") not in ("男", "女"):
                raise ValueError(
                    f"第 {index} 張分鏡角色必須使用「男」或「女」"
                )
        seen.add(title)

    missing = [title for title in required if title not in seen]
    if missing:
        raise ValueError(
            "預製片沒有涵蓋所有原稿章節：" + "；".join(missing[:10])
        )

    spoken_chars = _spoken_chars(story)
    if spoken_chars < int(target_min_chars):
        raise ValueError(
            f"預製片口播只有 {spoken_chars:,} 字，低於最低要求 "
            f"{int(target_min_chars):,} 字"
        )
    if spoken_chars > int(target_max_chars):
        raise ValueError(
            f"預製片口播 {spoken_chars:,} 字，超過本集預製片上限 "
            f"{int(target_max_chars):,} 字；請在製片前調整，不在 Actions 內呼叫模型修稿"
        )

    stance_metrics = validate_channel_stance(story)

    mascot_metrics = _mascot_banter_metrics(story)
    if mascot_metrics["mascot_moment_count"] < 3:
        raise ValueError(
            "Mini Story 缺少以太喵／比特汪的情境式角色梗："
            f"目前只有 {mascot_metrics['mascot_moment_count']} 段，至少需要 3 段實際口播"
        )
    if mascot_metrics["banter_exchange_count"] < 2:
        raise ValueError(
            "Mini Story 缺少雙主持人接梗互動：至少需要 2 組男／女連續對話，"
            "且兩句都要有自然的貓狗角色表現"
        )


    normalized = normalizer(
        json.dumps(story, ensure_ascii=False), [], prices, require_source=True
    )
    normalized_slides = normalized.get("slides") or []
    if len(normalized_slides) != len(slides):
        raise ValueError(
            "預製片標準化後投影片數量改變："
            f"原始 {len(slides)} 張、標準化 {len(normalized_slides)} 張"
        )
    if not normalized_slides:
        raise ValueError("預製片標準化後沒有可用投影片")

    # Normalization converts dialogue objects to the renderer's stable
    # (role, text) tuples. Preserve the validated editorial metadata separately
    # so the final QA report does not lose structured identity evidence.
    normalized["_mascot_metrics"] = dict(mascot_metrics)
    return normalized, {
        "source_sha256": expected_hash,
        "section_count": len(required),
        "slide_count": len(normalized_slides),
        "spoken_chars": spoken_chars,
        "mascot_moment_count": mascot_metrics["mascot_moment_count"],
        "banter_exchange_count": mascot_metrics["banter_exchange_count"],
        "structured_mascot_moment_count": mascot_metrics.get("structured_mascot_moment_count", 0),
        "structured_banter_exchange_count": mascot_metrics.get("structured_banter_exchange_count", 0),
        "channel_stance_required": stance_metrics["channel_stance_required"],
        "channel_stance_present": stance_metrics["channel_stance_present"],
    }
