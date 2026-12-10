"""Pre-TTS duration estimation and source-grounded Book Deep Dive expansion."""
from __future__ import annotations

import json
import math
import os
import re

TARGET_MINUTES = 20
MIN_FINAL_MINUTES = 10
MAX_FINAL_MINUTES = None  # No upper duration limit for Book Deep Dive.
HARD_MAX_FINAL_MINUTES = None  # Compatibility alias; no duration ceiling.
BRANDING_SECONDS = 31.5
DEFAULT_CHARS_PER_SECOND = 5.85
MAX_SUPPLEMENT_ATTEMPTS = 2


class SupplementBudgetExceeded(ValueError):
    """AI-generated additions exceeded the precomputed hard character budget."""


ACT_RE = re.compile(r"^(第[一二三四五六七八九十百零〇\d]+幕[：:].+)$", re.M)


def estimate_speech_seconds(spoken_chars: int, chars_per_second: float | None = None) -> float:
    rate = float(chars_per_second or os.getenv(
        "BOOK_DEEP_DIVE_ESTIMATED_CHARS_PER_SECOND", DEFAULT_CHARS_PER_SECOND
    ))
    if rate <= 0:
        raise ValueError("預估 TTS 語速必須大於 0 字元／秒")
    return max(0, int(spoken_chars)) / rate


def _spoken_chars(script_text: str) -> int:
    speaker = re.compile(r"^主持人\s*[AB](?:（[^）]*）|\([^)]*\))?[：:]\s*(.*)$")
    return sum(
        len(match.group(1).strip())
        for line in str(script_text or "").splitlines()
        if (match := speaker.match(line.strip()))
    )


def _supplement_prompt(script_text: str, research: dict, needed_chars: int, max_added_chars: int | None = None) -> str:
    book = research.get("book") or {}
    claims = research.get("claims") or []
    facts = research.get("evidence_facts") or []
    timeline = research.get("event_timeline") or []
    source_ids = {str(item.get("id")) for item in research.get("sources") or []}
    grounded_claims = [
        item for item in claims
        if set(item.get("source_ids") or []).issubset(source_ids)
    ]
    evidence = {
        "book": book,
        "claims": grounded_claims,
        "evidence_facts": facts[:50],
        "event_timeline": timeline[:40],
        "fact_check_notes": research.get("fact_check_notes") or [],
    }
    acts = [match.group(1) for match in ACT_RE.finditer(script_text)]
    return (
        "你是《幣看深潛》的專業節目編劇。請為既有 Book Deep Dive 逐字稿補充"
        "有分析價值的雙主持人對話，目的是補足實際語音時間，不是灌水。\n"
        f"本次目標新增 {needed_chars} 個口播字元；硬性上限 {int(max_added_chars if max_added_chars is not None else needed_chars)} 個字元，絕不可超過。\n"
        "只可使用下方研究資料；沒有來源支持的事實、數字、引言、日期一律不可新增。"
        "可以增加解釋、因果拆解、不同觀點、限制、反方問題與觀眾可帶走的判斷框架，"
        "但必須清楚區分事實與分析。不得重複原稿、空泛寒暄、重述結論或用停頓充時。\n"
        "只能補充到以下六幕，每幕的 section 必須完全符合其中一個標題；"
        "新增對白需自然交替主持人 A（比特汪）與主持人 B（以太喵），每段 80～220 字。"
        "本次只需優先提供 4 段對白（兩組完整 A/B 往返），全部新增字數不得超過硬性上限；"
        "若預算不足，不要替六幕全部補稿，也不要輸出超長內容。\n"
        "輸出純 JSON：{\"additions\":[{\"section\":\"完整幕標題\","
        "\"dialogue\":[{\"speaker\":\"A\",\"text\":\"...\"},"
        "{\"speaker\":\"B\",\"text\":\"...\"}]}]}。"
        "每個新增段落必須具體、有資訊密度，勿輸出 Markdown。\n"
        f"六幕標題：{json.dumps(acts, ensure_ascii=False)}\n"
        f"研究依據：{json.dumps(evidence, ensure_ascii=False)}\n"
        f"既有逐字稿（避免重複）：\n{script_text}"
    )


def _fit_dialogue_to_budget(text: str, budget: int) -> str:
    """Keep a complete, sentence-bounded utterance inside its allocated character budget."""
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    budget = max(0, int(budget))
    if len(value) <= budget:
        return value
    if budget < 60:
        return ""
    candidate = value[:budget]
    boundaries = [match.end() for match in re.finditer(r"[。！？!?；;]", candidate)]
    safe_end = max((position for position in boundaries if position >= 60), default=0)
    if safe_end:
        return candidate[:safe_end].rstrip()
    # Some generated Chinese narration contains long unpunctuated clauses.
    # A hard character boundary is safer than discarding the entire valid pair.
    return candidate.rstrip(" ，、：:") + "。"


def _apply_additions(script_text: str, payload: dict, *, max_added_chars: int | None = None) -> tuple[str, int]:
    """Apply only complete alternating A/B exchanges, clipping them to the exact budget."""
    additions = payload.get("additions")
    if not isinstance(additions, list) or not additions:
        raise ValueError("AI 補稿回應缺少 additions")
    valid_sections = [line.strip() for line in script_text.splitlines() if re.match(r"^第.+幕[：:].+$", line.strip())]
    inserted = {}
    added_chars = 0
    original_chars = 0
    budget = int(max_added_chars) if max_added_chars is not None else None
    if budget is not None and budget < 120:
        raise ValueError("本次補稿預算不足 120 字，拒絕產生不完整對話")

    for block in additions:
        if not isinstance(block, dict):
            raise ValueError("AI 補稿章節格式錯誤")
        section = str(block.get("section") or "").strip()
        if section not in valid_sections:
            raise ValueError(f"AI 補稿使用未知章節：{section[:80]}")
        dialogue = block.get("dialogue")
        if not isinstance(dialogue, list) or len(dialogue) < 2:
            raise ValueError(f"{section} 至少需要一組雙主持人對話")
        accepted_lines = []
        previous = None
        # Never keep a one-sided exchange: process A/B in complete pairs.
        for pair_start in range(0, len(dialogue) - 1, 2):
            pair = dialogue[pair_start:pair_start + 2]
            normalized = []
            for item in pair:
                if not isinstance(item, dict):
                    raise ValueError("AI 補稿對白格式錯誤")
                speaker = str(item.get("speaker") or "").strip().upper()
                text = re.sub(r"\s+", " ", str(item.get("text") or "")).strip()
                if speaker not in ("A", "B") or speaker == previous:
                    raise ValueError("AI 補稿主持人必須使用 A/B 並交替發言")
                if len(text) < 60 or re.search(r"\b(?:TODO|TBD|lorem ipsum)\b", text, re.I):
                    raise ValueError("AI 補稿每段對白至少 60 字且不可含未完成占位文字")
                normalized.append((speaker, text))
                previous = speaker
                original_chars += len(text)

            remaining = budget - added_chars if budget is not None else 520
            if remaining < 120:
                break
            first_budget = min(260, max(60, remaining // 2))
            first_text = _fit_dialogue_to_budget(normalized[0][1], first_budget)
            second_budget = min(260, remaining - len(first_text))
            second_text = _fit_dialogue_to_budget(normalized[1][1], second_budget)
            # If the first utterance was short, give its unused allocation to B.
            if len(first_text) < first_budget and len(second_text) < len(normalized[1][1]):
                second_text = _fit_dialogue_to_budget(
                    normalized[1][1], min(260, remaining - len(first_text))
                )
            if len(first_text) < 60 or len(second_text) < 60:
                break
            accepted_lines.extend([
                f"主持人 {normalized[0][0]}：{first_text}",
                f"主持人 {normalized[1][0]}：{second_text}",
            ])
            added_chars += len(first_text) + len(second_text)
            if budget is not None and added_chars >= budget:
                break
        if accepted_lines:
            inserted.setdefault(section, []).extend(accepted_lines)
        if budget is not None and added_chars >= budget:
            break

    if added_chars < 120:
        raise ValueError("AI 補稿內容量不足，拒絕以少量文字假裝完成補稿")
    if budget is not None and added_chars > budget:
        raise RuntimeError("內部錯誤：補稿裁切後仍超出字數預算")

    lines = script_text.splitlines()
    output = []
    current_section = None
    for line in lines:
        if re.match(r"^第.+幕[：:].+$", line.strip()):
            if current_section in inserted:
                output.extend(inserted.pop(current_section))
            current_section = line.strip()
        output.append(line)
    if current_section in inserted:
        output.extend(inserted.pop(current_section))
    if inserted:
        raise ValueError(f"補稿章節未成功插入：{sorted(inserted)}")
    return "\n".join(output).rstrip() + "\n", added_chars


def prepare_duration_script(
    script_text: str,
    research: dict,
    *,
    min_final_seconds: float = MIN_FINAL_MINUTES * 60,
    target_final_seconds: float = TARGET_MINUTES * 60,
    max_final_seconds: float | None = None,
    branding_seconds: float = BRANDING_SECONDS,
    generator=None,
    max_attempts: int = MAX_SUPPLEMENT_ATTEMPTS,
    chars_per_second: float | None = None,
) -> tuple[str, dict]:
    """Estimate narration and strictly budget each AI supplement against the hard ceiling."""
    if not (0 < min_final_seconds < target_final_seconds):
        raise ValueError("片長設定必須符合 0 < 最低片長 < 本集目標片長")
    if max_final_seconds is not None and not target_final_seconds < max_final_seconds:
        raise ValueError("若有設定上限，必須高於本集目標片長")
    if branding_seconds < 0 or branding_seconds >= min_final_seconds:
        raise ValueError("固定片頭片尾時間必須大於等於 0 且短於成片下限")

    min_speech = min_final_seconds - branding_seconds
    target_speech = target_final_seconds - branding_seconds
    max_speech = max_final_seconds - branding_seconds if max_final_seconds is not None else None
    soft_min_final_seconds = min_final_seconds
    rate = float(chars_per_second or os.getenv("BOOK_DEEP_DIVE_ESTIMATED_CHARS_PER_SECOND", DEFAULT_CHARS_PER_SECOND))
    if rate <= 0:
        raise ValueError("BOOK_DEEP_DIVE_ESTIMATED_CHARS_PER_SECOND 必須大於 0")

    hard_max_spoken_chars = math.floor(max_speech * rate) if max_speech is not None else None
    target_spoken_chars = math.floor(target_speech * rate)
    generator = generator or _default_generator
    attempts = []
    current = script_text
    max_attempts = max(0, min(int(max_attempts), MAX_SUPPLEMENT_ATTEMPTS))

    for attempt in range(max_attempts + 1):
        chars = _spoken_chars(current)
        estimated = estimate_speech_seconds(chars, rate)
        if max_speech is not None and (chars > hard_max_spoken_chars or estimated > max_speech):
            raise RuntimeError("原稿超過明確設定的片長上限；停止後續 TTS／渲染，不自動刪改已核准內容。")

        # The selected episode target and acceptance range are supplied by its editorial policy.
        if estimated >= target_speech - 45:
            break
        if attempt >= max_attempts:
            break

        target_gap_chars = max(0, target_spoken_chars - chars)
        hard_remaining_chars = max(0, hard_max_spoken_chars - chars) if hard_max_spoken_chars is not None else target_gap_chars
        max_added_chars = min(target_gap_chars, hard_remaining_chars)
        if max_added_chars < 120:
            print("[Book Deep Dive Duration] 剩餘可補字數不足 120 字；不再呼叫 AI。")
            break
        needed = max_added_chars
        budget_note = (
            f"剩餘上限容量 {hard_remaining_chars:,} 字。"
            if hard_max_spoken_chars is not None else "本集不設片長上限。"
        )
        print(
            f"[Book Deep Dive Duration] 原稿 {chars:,} 字／預估成片 "
            f"{(estimated + branding_seconds) / 60:.2f} 分鐘；"
            f"第 {attempt + 1}/{max_attempts} 次補稿，目標新增 {needed:,} 字。"
            + budget_note
        )

        try:
            payload = generator(
                _supplement_prompt(current, research, needed, max_added_chars)
            )
            if isinstance(payload, str):
                candidate = payload.strip()
                fenced = re.fullmatch(r"\x60\x60\x60(?:json)?\s*(.*?)\s*\x60\x60\x60", candidate, re.S | re.I)
                if fenced:
                    candidate = fenced.group(1).strip()
                payload = json.loads(candidate)
            candidate_script, added = _apply_additions(
                current, payload, max_added_chars=max_added_chars
            )
        except (SupplementBudgetExceeded, ValueError) as error:
            attempts.append({
                "attempt": attempt + 1,
                "status": "rejected",
                "max_added_chars": max_added_chars,
                "reason": str(error)[:500],
                "spoken_chars_before": chars,
                "estimated_final_minutes_before": round(
                    (estimated + branding_seconds) / 60, 3
                ),
            })
            print(
                f"[Book Deep Dive Duration] 第 {attempt + 1} 次補稿未採用：{error}；"
                "原稿保持不變，將使用剩餘補稿次數重新生成。"
            )
            continue

        candidate_chars = _spoken_chars(candidate_script)
        candidate_estimated = estimate_speech_seconds(candidate_chars, rate)
        if max_speech is not None and (candidate_chars > hard_max_spoken_chars or candidate_estimated > max_speech):
            attempts.append({
                "attempt": attempt + 1,
                "status": "rejected",
                "added_chars": added,
                "max_added_chars": max_added_chars,
                "reason": "candidate_exceeds_hard_duration_ceiling",
                "spoken_chars_before": chars,
                "spoken_chars_after": candidate_chars,
            })
            continue

        current = candidate_script
        attempts.append({
            "attempt": attempt + 1,
            "status": "accepted",
            "added_chars": added,
            "max_added_chars": max_added_chars,
            "remaining_hard_budget_chars": (max(0, hard_max_spoken_chars - candidate_chars) if hard_max_spoken_chars is not None else None),
            "estimated_speech_seconds_after": round(candidate_estimated, 3),
            "estimated_final_minutes_after": round(
                (candidate_estimated + branding_seconds) / 60, 3
            ),
        })

    chars = _spoken_chars(current)
    estimated = estimate_speech_seconds(chars, rate)
    final_seconds = estimated + branding_seconds
    soft_target_warning = (
        not (min_final_seconds <= final_seconds <= max_final_seconds)
        if max_final_seconds is not None else final_seconds < target_final_seconds - 45
    )
    report = {
        "status": "passed" if final_seconds >= min_final_seconds and (max_final_seconds is None or final_seconds <= max_final_seconds) else "failed",
        "duration_policy": "episode_target_with_configured_acceptance",
        "soft_target_band_minutes": [round(min_final_seconds / 60, 3), (round(max_final_seconds / 60, 3) if max_final_seconds is not None else None)],
        "soft_target_warning": soft_target_warning,
        "soft_target_note": (
            f"{target_final_seconds / 60:.0f} 分鐘為本集製作目標；"
            + (f"正式成片驗收範圍為 {min_final_seconds / 60:.0f}～{max_final_seconds / 60:.0f} 分鐘。"
               if max_final_seconds is not None else f"正式成片只要求至少 {min_final_seconds / 60:.0f} 分鐘，不設上限。")
        ),
        "hard_max_final_minutes": (round(max_final_seconds / 60, 3) if max_final_seconds is not None else None),
        "target_final_minutes": round(target_final_seconds / 60, 3),
        "accepted_final_minutes": [round(min_final_seconds / 60, 3), (round(max_final_seconds / 60, 3) if max_final_seconds is not None else None)],
        "branding_seconds_reserved": branding_seconds,
        "estimated_chars_per_second": rate,
        "spoken_chars": chars,
        "hard_max_spoken_chars": hard_max_spoken_chars,
        "remaining_hard_spoken_chars": (max(0, hard_max_spoken_chars - chars) if hard_max_spoken_chars is not None else None),
        "target_spoken_chars": target_spoken_chars,
        "estimated_speech_seconds": round(estimated, 3),
        "estimated_final_seconds": round(final_seconds, 3),
        "estimated_final_minutes": round(final_seconds / 60, 3),
        "supplement_attempts": attempts,
        "supplement_attempt_count": len(attempts),
        "max_supplement_attempts": max_attempts,
        "remaining_supplement_needed": final_seconds < target_final_seconds - 45,
        "minimum_duration_met": final_seconds >= min_final_seconds,
        "maximum_duration_met": (final_seconds <= max_final_seconds if max_final_seconds is not None else None),
    }
    if final_seconds < min_final_seconds:
        raise RuntimeError(
            f"Book Deep Dive 經 {len(attempts)} 次補稿後，預估成片仍只有 "
            f"{final_seconds / 60:.2f} 分鐘，低於 {min_final_seconds / 60:.0f} 分鐘最低驗收線；"
            "在 TTS／Revideo 前停止，避免浪費渲染時間。"
        )
    if max_final_seconds is not None and final_seconds > max_final_seconds:
        raise RuntimeError(
            f"Book Deep Dive 預估成片 {final_seconds / 60:.2f} 分鐘，"
            f"超過明確設定的 {max_final_seconds / 60:.0f} 分鐘上限；在 TTS／Revideo 前停止。"
        )
    if soft_target_warning:
        print(
            f"[Book Deep Dive Duration] 已達最低 {min_final_seconds / 60:.0f} 分鐘；"
            f"實際預估 {final_seconds / 60:.2f} 分鐘，超過目標不構成失敗。"
        )
    return current, report


def _default_generator(prompt: str) -> dict:
    from scripts.ai_provider import call_gemini
    result = call_gemini(
        prompt,
        max_output_tokens=5000,
        timeout=240,
        json_mode=True,
    )
    return json.loads(result)
