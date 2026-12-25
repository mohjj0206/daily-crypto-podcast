"""Editorial brief parsing, source grounding, and narration validation."""

import json
import re

from presentation import sanitize_text
from scripts.text import clean_slide_title, clean_txt, remove_publish_time, silence_gap_leaks


def _reference_news(mdata):
    if not isinstance(mdata, dict):
        return []
    raw = mdata.get("news") or mdata.get("entries") or []
    items = []
    for item in raw:
        entry = item[1] if isinstance(item, (list, tuple)) and len(item) == 2 else item
        if not isinstance(entry, dict):
            continue
        title = clean_slide_title(clean_txt(entry.get("title") or ""))[:32]
        summary = remove_publish_time(clean_txt(entry.get("summary") or entry.get("description") or ""))[:160]
        if title or summary:
            items.append((title or "市場焦點", summary or title or "市場焦點"))
    return items


def _pad_slide_news(news, mdata):
    """只保留可回指本次 RSS 來源的新聞卡；不接受無來源的模型自創新聞。"""
    raw = (mdata or {}).get("news") or (mdata or {}).get("entries") or []
    source_rows = []
    for index, item in enumerate(raw, 1):
        entry = item[1] if isinstance(item, (list, tuple)) and len(item) == 2 else item
        if isinstance(entry, dict):
            source_rows.append((index, entry))

    def resolve_source(item):
        try:
            number = int(item.get("source_news_number"))
        except (TypeError, ValueError):
            number = 0
        if number:
            return next((entry for index, entry in source_rows if index == number), None), number
        source_title = str(item.get("source_title") or "").strip()
        if not source_title:
            return None, None
        from data.news import _event_title_similarity
        ranked = [
            (_event_title_similarity(source_title, str(entry.get("title") or "")), index, entry)
            for index, entry in source_rows
        ]
        if not ranked:
            return None, None
        score, index, entry = max(ranked, key=lambda row: row[0])
        return (entry, index) if score >= 0.35 else (None, None)

    cleaned = []
    if isinstance(news, list):
        for item in news:
            if not isinstance(item, dict) or not (item.get("slide_title") or item.get("positive")):
                continue
            entry, source_number = resolve_source(item)
            if not entry:
                continue
            normalized = dict(item)
            normalized["source_news_number"] = source_number
            normalized["source_title"] = str(entry.get("title") or "")
            normalized["event_sources"] = list(
                entry.get("event_sources") or [entry.get("source_name") or "未標示來源"]
            )
            normalized["event_source_count"] = int(
                entry.get("event_source_count") or len(normalized["event_sources"])
            )
            cleaned.append(normalized)
            if len(cleaned) == 3:
                break
        return cleaned

    for index, (title, summary) in enumerate(_reference_news(mdata)[:3], 1):
        cleaned.append({
            "source_news_number": index,
            "source_title": title,
            "slide_title": title,
            "positive": summary,
            "risk": "",
        })
    return cleaned


def _pad_slide_week(week, mdata):
    """只保留編輯判斷認為有證據支持的情境；不固定補滿三條預測。"""
    if not isinstance(week, list):
        return []
    return [str(item).strip() for item in week if str(item).strip()][:3]


def _normalize_facts(raw_facts):
    """總編輯 facts -> 結構化查證事實清單（優化第一階段 explicit facts 供給）。

    只保留 value 可解析為數字的項目；缺欄位標 "unknown" 不編造；
    entity/period/source/unit/kind 截斷防呆，sign 只接受 -1/0/1；
    以 (entity, value, period) 去重，上限 16 項。模型沒輸出或形狀
    不對時回空清單，下游自動退回 semantic_numbers 同源對照，
    不擋寫稿、不擋出片。
    """
    if not isinstance(raw_facts, list):
        return []
    facts, seen = [], set()
    for item in raw_facts:
        if not isinstance(item, dict):
            continue
        value = item.get("value")
        if isinstance(value, str):
            try:
                value = float(value.replace(",", "").strip())
            except ValueError:
                continue
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        entity = str(item.get("entity") or "").strip()[:40] or "unknown"
        period = str(item.get("period") or "").strip()[:40] or "unknown"
        key = (entity, float(value), period)
        if key in seen:
            continue
        seen.add(key)
        _raw_sign = item.get("sign")
        if isinstance(_raw_sign, str) and _raw_sign.strip() in ("+", "-"):
            sign = 1 if _raw_sign.strip() == "+" else -1
        else:
            try:
                sign = int(_raw_sign or 0)
            except (TypeError, ValueError):
                sign = 0
        facts.append({
            "value": value,
            "entity": entity,
            "period": period,
            "source": str(item.get("source") or "").strip()[:60] or "unknown",
            "unit": str(item.get("unit") or "").strip()[:20],
            "sign": sign if sign in (-1, 0, 1) else 0,
            "kind": str(item.get("kind") or "").strip()[:30],
            "published_period": str(
                item.get("published_period") or "").strip()[:40],
        })
        if len(facts) >= 16:
            break
    return facts


def _parse_editorial_brief(raw_text, mdata=None, slide_title_count=14):
    text = str(raw_text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    payload = {}
    if start >= 0 and end > start:
        try:
            payload = json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass

    editorial_lead = silence_gap_leaks(sanitize_text(payload.get("editorial_lead") or "")).strip()
    if not editorial_lead:
        # 模型漏填主軸時，從本次市場資料推導，不塞入每天都相同的萬用句。
        from scripts.editorial import suggest_editorial_lead

        editorial_lead = suggest_editorial_lead(mdata or {})
    title = (
        str(payload.get("title") or "").strip()
        or str(payload.get("editorial_lead") or "").strip()[:32]
        or editorial_lead[:32]
        or "加密市場焦點調查"
    )
    core_conflict = silence_gap_leaks(sanitize_text(payload.get("core_conflict") or "")).strip()
    smart_money_intent = silence_gap_leaks(sanitize_text(payload.get("smart_money_intent") or "")).strip()
    bull_case = silence_gap_leaks(sanitize_text(payload.get("bull_case") or "")).strip()
    bear_case = silence_gap_leaks(sanitize_text(payload.get("bear_case") or "")).strip()
    opening_hook = silence_gap_leaks(sanitize_text(payload.get("opening_hook") or "")).strip()
    narrative_flow = str(payload.get("narrative_flow") or "").strip()
    evidence_notes = silence_gap_leaks(sanitize_text(payload.get("evidence_notes") or "")).strip()
    counter_evidence = silence_gap_leaks(sanitize_text(payload.get("counter_evidence") or "")).strip()
    unknowns = silence_gap_leaks(sanitize_text(payload.get("unknowns") or "")).strip()

    slide_news = _pad_slide_news(payload.get("slide_news"), mdata)
    slide_week = _pad_slide_week(payload.get("slide_week"), mdata)
    raw_titles = payload.get("slide_titles") if isinstance(payload.get("slide_titles"), list) else []
    slide_titles = [str(item).strip() for item in raw_titles if str(item).strip()]
    slide_plan = payload.get("slide_plan") if isinstance(payload.get("slide_plan"), list) else []

    return {
        "title": title,
        "editorial_lead": editorial_lead,
        "core_conflict": core_conflict,
        "smart_money_intent": smart_money_intent,
        "bull_case": bull_case,
        "bear_case": bear_case,
        "opening_hook": opening_hook,
        "narrative_flow": narrative_flow,
        "evidence_notes": evidence_notes,
        "counter_evidence": counter_evidence,
        "unknowns": unknowns,
        "slide_titles": slide_titles,
        "slide_plan": slide_plan,
        "facts": _normalize_facts(payload.get("facts")),
        "slide_news": slide_news,
        "slide_week": slide_week,
    }


def _ensure_slide_anchors(script, slide_count):
    """只驗證逐字稿明確產生的分鏡錨點；絕不把缺失錨點平均塞進錯誤段落。"""
    anchors = [
        int(value)
        for value in re.findall(r"\[SLIDE_(\d+)\]", str(script or ""))
    ]
    expected = list(range(1, slide_count + 1))
    if anchors != expected:
        raise RuntimeError(
            "逐字稿分鏡錨點缺失、重複或順序錯誤，拒絕產生與口播不一致的簡報。"
            f" expected={expected}, actual={anchors}"
        )
    return script


def _slide_narration_metrics(script, slide_count):
    """Measure real narration under each slide anchor, not just whole-script length."""
    text = str(script or "")
    matches = list(re.finditer(r"\[SLIDE_(\d+)\]", text))
    metrics = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        segment = text[match.end():end]
        spoken = re.sub(r"\[[a-z_]+\]", "", segment, flags=re.IGNORECASE)
        spoken = re.sub(r"(?m)^\s*(?:男|女|比特汪|以太喵)\s*[:：]", "", spoken)
        metrics.append({
            "slide_number": int(match.group(1)),
            "spoken_chars": _spoken_chars(spoken),
        })
    by_number = {item["slide_number"]: item["spoken_chars"] for item in metrics}
    return [
        {"slide_number": number, "spoken_chars": by_number.get(number, 0)}
        for number in range(1, max(0, int(slide_count)) + 1)
    ]


def _spoken_chars(text):
    """口播字數唯一口徑：spoken_char_count（見 scripts/content_integrity）。

    run 49108840641 教訓：pipeline 稱 3,438、驗收自算 3,477，差 39 字——
    原因有二：(1) 劇本階段只計劇本檔，渲染器補的結尾致意句（30 字）沒
    計入；(2) 驗收用 raw len 計入段落內空白（9 字），pipeline 計數去空
    白。從此全線只用 spoken_char_count：去 [SLIDE_n]／情緒標記／角色
    前綴／全部空白；最終口播字數以渲染後對話清單重算（見
    media/main_renderer._final_spoken_chars）。
    """
    from scripts.content_integrity import spoken_char_count

    return spoken_char_count(text)


def _log_length_gate(count, label):
    if count >= 4800:
        print(f"{label} {count} 字，進入後續流程。")
    elif count >= 3200:
        print(f"警告：{label} {count} 字，低於 4800，已達 3200，放行。")
    else:
        print(f"警告：{label} {count} 字，低於 3200，仍放行以免整集中斷。")


# ── YouTube Metadata（由 scripts.youtube_metadata 提供）────────────

from scripts.youtube_metadata import (
    _generate_yt_chapters,
    _generate_yt_highlights,
    _generate_yt_title,
)
