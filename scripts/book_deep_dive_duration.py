"""Pre-TTS duration estimation and source-grounded Book Deep Dive expansion."""
from __future__ import annotations

import json
import math
import os
import re

TARGET_MINUTES = 20
MIN_FINAL_MINUTES = 18
MAX_FINAL_MINUTES = 22  # Soft target band; not a publish blocker.
HARD_MAX_FINAL_MINUTES = 30  # Safety ceiling against runaway scripts.
BRANDING_SECONDS = 31.5
DEFAULT_CHARS_PER_SECOND = 5.85
MAX_SUPPLEMENT_ATTEMPTS = 2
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


def _supplement_prompt(script_text: str, research: dict, needed_chars: int) -> str:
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
        f"本次最多新增 {needed_chars} 個口播字元，這是硬性上限，不得超過；若無法在預算內完成，請少量補充。\n"
        "只可使用下方研究資料；沒有來源支持的事實、數字、引言、日期一律不可新增。"
        "可以增加解釋、因果拆解、不同觀點、限制、反方問題與觀眾可帶走的判斷框架，"
        "但必須清楚區分事實與分析。不得重複原稿、空泛寒暄、重述結論或用停頓充時。\n"
        "只能補充到以下六幕，每幕的 section 必須完全符合其中一個標題；"
        "新增對白需自然交替主持人 A（比特汪）與主持人 B（以太喵），每段 80～220 字。\n"
        "輸出純 JSON：{\"additions\":[{\"section\":\"完整幕標題\","
        "\"dialogue\":[{\"speaker\":\"A\",\"text\":\"...\"},"
        "{\"speaker\":\"B\",\"text\":\"...\"}]}]}。"
        "每個新增段落必須具體、有資訊密度，勿輸出 Markdown。\n"
        f"六幕標題：{json.dumps(acts, ensure_ascii=False)}\n"
        f"研究依據：{json.dumps(evidence, ensure_ascii=False)}\n"
        f"既有逐字稿（避免重複）：\n{script_text}"
    )


def _apply_additions(script_text: str, payload: dict) -> tuple[str, int]:
    additions = payload.get("additions")
    if not isinstance(additions, list) or not additions:
        raise ValueError("AI 補稿回應缺少 additions")
    valid_sections = [match.group(1) for match in ACT_RE.finditer(script_text)]
    inserted = {}
    added_chars = 0
    for block in additions:
        if not isinstance(block, dict):
            raise ValueError("AI 補稿章節格式錯誤")
        section = str(block.get("section") or "").strip()
        if section not in valid_sections:
            raise ValueError(f"AI 補稿使用未知章節：{section[:80]}")
        dialogue = block.get("dialogue")
        if not isinstance(dialogue, list):
            raise ValueError(f"{section} 缺少 dialogue 陣列")
        lines = []
        previous = None
        for item in dialogue:
            if not isinstance(item, dict):
                raise ValueError("AI 補稿對白格式錯誤")
            speaker = str(item.get("speaker") or "").strip().upper()
            text = re.sub(r"\s+", " ", str(item.get("text") or "")).strip()
            if speaker not in ("A", "B") or speaker == previous:
                raise ValueError("AI 補稿主持人必須使用 A/B 並交替發言")
            if not 60 <= len(text) <= 260:
                raise ValueError("AI 補稿每段對白必須介於 60～260 字元")
            if re.search(r"\b(?:TODO|TBD|lorem ipsum)\b", text, re.I):
                raise ValueError("AI 補稿含有未完成占位文字")
            lines.append(f"主持人 {speaker}：{text}")
            added_chars += len(text)
            previous = speaker
        if len(lines) < 2:
            raise ValueError(f"{section} 至少需要一組雙主持人對話")
        inserted.setdefault(section, []).extend(lines)
    if added_chars < 120:
        raise ValueError("AI 補稿內容量不足，拒絕以少量文字假裝完成補稿")

    lines = script_text.splitlines()
    output = []
    current_section = None
    for line in lines:
        if ACT_RE.match(line.strip()):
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
    max_final_seconds: float = HARD_MAX_FINAL_MINUTES * 60,
    branding_seconds: float = BRANDING_SECONDS,
    generator=None,
    max_attempts: int = MAX_SUPPLEMENT_ATTEMPTS,
) -> tuple[str, dict]:
    """Estimate narration before TTS; add grounded dialogue at most twice."""
    if not (0 < min_final_seconds < target_final_seconds < max_final_seconds):
        raise ValueError("片長設定必須符合正數下限 < 目標 < 硬性安全上限")
    min_speech = min_final_seconds - branding_seconds
    target_speech = target_final_seconds - branding_seconds
    max_speech = max_final_seconds - branding_seconds
    soft_min_final_seconds = min_final_seconds
    soft_max_final_seconds = MAX_FINAL_MINUTES * 60
    rate = float(os.getenv("BOOK_DEEP_DIVE_ESTIMATED_CHARS_PER_SECOND", DEFAULT_CHARS_PER_SECOND))
    if rate <= 0:
        raise ValueError("BOOK_DEEP_DIVE_ESTIMATED_CHARS_PER_SECOND 必須大於 0")
    generator = generator or _default_generator
    attempts = []
    current = script_text
    for attempt in range(max(0, min(int(max_attempts), MAX_SUPPLEMENT_ATTEMPTS)) + 1):
        chars = _spoken_chars(current)
        estimated = estimate_speech_seconds(chars, rate)
        if estimated > max_speech:
            raise RuntimeError(
                f"原稿預估成片 {(estimated + branding_seconds) / 60:.2f} 分鐘，"
                f"超過 {max_final_seconds / 60:.0f} 分鐘硬性安全上限；"
                "為避免失控的超長影片，停止後續 TTS／渲染。"
            )
        # 18–22 minutes is a soft target band. Never reject a usable script
        # merely because it is slightly short/long; supplement only when it is
        # meaningfully below the 20-minute target.
        if estimated >= target_speech - 45:
            break
        if attempt >= max_attempts:
            break
        # Reserve headroom to the hard ceiling and cap each model response.
        remaining_hard_chars = max(0, math.floor((max_speech - estimated) * rate))
        needed = min(remaining_hard_chars, max(120, math.ceil((target_speech - estimated) * rate)))
        if needed < 120:
            break
        print(
            f"[Book Deep Dive Duration] 原稿預估 {estimated / 60:.2f} 分鐘，"
            f"低於 20 分鐘目標；啟動第 {attempt + 1}/{max_attempts} 次內容補充，"
            f"預計新增約 {needed} 字。"
        )
        payload = generator(_supplement_prompt(current, research, needed))
        if isinstance(payload, str):
            candidate = payload.strip()
            fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", candidate, re.S | re.I)
            if fenced:
                candidate = fenced.group(1).strip()
            payload = json.loads(candidate)
        candidate, added = _apply_additions(current, payload)
        candidate_seconds = estimate_speech_seconds(_spoken_chars(candidate), rate)
        if candidate_seconds > max_speech:
            attempts.append({
                "attempt": attempt + 1,
                "added_chars": added,
                "rejected": True,
                "reason": "candidate_exceeds_hard_duration_budget",
                "estimated_final_minutes": round((candidate_seconds + branding_seconds) / 60, 3),
                "hard_max_final_minutes": round(max_final_seconds / 60, 3),
            })
            print("[Book Deep Dive Duration] 補稿超過硬性預算，拒絕本次候選稿；保留原稿並繼續安全檢查。")
            continue
        current = candidate
        attempts.append({
            "attempt": attempt + 1,
            "added_chars": added,
            "estimated_speech_seconds_after": round(estimate_speech_seconds(_spoken_chars(current), rate), 3),
            "remaining_hard_budget_chars": max(0, math.floor((max_speech - estimate_speech_seconds(_spoken_chars(current), rate)) * rate)),
        })

    chars = _spoken_chars(current)
    estimated = estimate_speech_seconds(chars, rate)
    report = {
        "status": "passed" if estimated <= max_speech else "failed",
        "duration_policy": "soft_target_with_hard_safety_ceiling",
        "soft_target_band_minutes": [MIN_FINAL_MINUTES, MAX_FINAL_MINUTES],
        "soft_target_warning": not (soft_min_final_seconds <= estimated + branding_seconds <= soft_max_final_seconds),
        "soft_target_note": "18–22 分鐘為建議區間，超出不阻擋影片；僅超過硬性安全上限才停止。",
        "hard_max_final_minutes": round(max_final_seconds / 60, 3),
        "target_final_minutes": TARGET_MINUTES,
        "accepted_final_minutes": [MIN_FINAL_MINUTES, MAX_FINAL_MINUTES],
        "branding_seconds_reserved": branding_seconds,
        "estimated_chars_per_second": rate,
        "spoken_chars": chars,
        "estimated_speech_seconds": round(estimated, 3),
        "estimated_final_seconds": round(estimated + branding_seconds, 3),
        "estimated_final_minutes": round((estimated + branding_seconds) / 60, 3),
        "supplement_attempts": attempts,
        "max_supplement_attempts": max_attempts,
        "remaining_supplement_needed": estimated + branding_seconds < target_final_seconds - 45,
    }
    if estimated > max_speech:
        raise RuntimeError(
            f"原稿經 {len(attempts)} 次補充後預估成片 "
            f"{(estimated + branding_seconds) / 60:.2f} 分鐘，超過 "
            f"{max_final_seconds / 60:.0f} 分鐘硬性安全上限；停止 TTS 與 Revideo。"
        )
    if report["soft_target_warning"]:
        print(
            f"[Book Deep Dive Duration] 軟性提醒：預估成片 "
            f"{report['estimated_final_minutes']:.2f} 分鐘，"
            "超出 18–22 分鐘建議區間，但不阻擋影片製作。"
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
