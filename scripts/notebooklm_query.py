"""Grounded NotebookLM Q&A adapter using the unofficial notebooklm-py client.

This module is optional at runtime. It never changes episode scripts and never
makes NotebookLM availability a prerequisite for rendering or publishing.
"""
import asyncio
import dataclasses
import json
import os
from typing import Any


def parse_research_answer(answer: str) -> dict[str, Any] | None:
    """Parse a JSON object from NotebookLM's answer, including fenced output."""
    text = str(answer or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _reference_payload(reference: Any) -> dict[str, Any]:
    if isinstance(reference, dict):
        return reference
    if dataclasses.is_dataclass(reference):
        return dataclasses.asdict(reference)
    fields = (
        "citation_number", "source_id", "source_title", "title",
        "url", "text", "source_name",
    )
    return {
        key: getattr(reference, key)
        for key in fields
        if getattr(reference, key, None) is not None
    }


def _normalise_notebook_id(value: str) -> str:
    value = str(value or "").strip()
    return value.split("/", 1)[1] if value.startswith("notebooks/") else value


async def _ask(notebook_id: str, question: str, source_ids: list[str] | None):
    from notebooklm import NotebookLMClient

    async with NotebookLMClient.from_storage(timeout=180) as client:
        result = await client.chat.ask(
            notebook_id,
            question,
            source_ids=source_ids or None,
        )
    answer = str(getattr(result, "answer", "") or "")
    references = getattr(result, "references", None) or []
    return {
        "answer": answer,
        "references": [_reference_payload(item) for item in references],
        "conversation_id": getattr(result, "conversation_id", None),
    }


def ask_notebooklm_research(
    notebook_id: str,
    question: str,
    source_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Ask NotebookLM using CI-provided browser auth JSON; return cited evidence.

    NOTEBOOKLM_AUTH_JSON is a high-sensitivity Google session credential and
    must only be stored as a GitHub Actions Secret. It is never written to disk,
    included in reports, or printed to logs.
    """
    auth_json = os.environ.get("NOTEBOOKLM_AUTH_JSON", "").strip()
    if not auth_json:
        return {
            "status": "skipped",
            "reason": "NOTEBOOKLM_AUTH_JSON secret is not configured",
        }
    try:
        # Fail early on malformed secret without echoing its contents.
        if not isinstance(json.loads(auth_json), dict):
            raise ValueError("Authentication JSON must be an object")
        notebook_id = _normalise_notebook_id(notebook_id)
        if not notebook_id:
            return {"status": "skipped", "reason": "Notebook ID is not configured"}
        result = asyncio.run(_ask(notebook_id, question, source_ids))
        answer = result.pop("answer", "")
        parsed_answer = parse_research_answer(answer)
        if not answer.strip():
            return {
                "status": "empty",
                "reason": "NotebookLM returned an empty answer",
                "references": result.get("references", []),
            }
        references = result.get("references", [])
        status = (
            "success" if parsed_answer is not None and references
            else "unstructured" if parsed_answer is None
            else "uncited"
        )
        return {
            "status": status,
            "answer": answer,
            "research": parsed_answer or {},
            "references": references,
            "citation_count": len(references),
            "conversation_id": result.get("conversation_id"),
        }
    except Exception as error:
        # Do not print exception details: third-party transports may include
        # request metadata. Keep diagnostics useful without risking cookie leaks.
        return {
            "status": "unavailable",
            "reason": "{}: NotebookLM query failed; details redacted".format(
                type(error).__name__
            ),
        }



def build_connection_check_question() -> str:
    """Return a strict Research Contract 3.0 smoke-test prompt for NotebookLM."""
    return """請只根據本筆記本目前已匯入、且你確實能讀取的來源，完成一次精簡的加密貨幣研究盤點。
請使用繁體中文，且只輸出一個合法 JSON 物件；不要輸出 Markdown、程式碼圍欄、前言或結語。
所有欄位都必須存在。沒有足夠來源支持的欄位請填空陣列 []，不可推測或捏造。
每一筆 evidence_facts 都必須在 source 欄位填入可辨識的來源標題或 URL；若無法提供來源，請不要把該項列為事實。
JSON 必須符合以下結構與欄位名稱：
{
  "core_question": "本次盤點要回答的核心問題",
  "source_inventory": [{"title": "來源標題", "source": "來源標題或 URL", "published_at": "發布日期或未知", "coverage": "涵蓋範圍或未知"}],
  "event_timeline": [{"date": "日期或未知", "event": "事件", "source": "來源標題或 URL"}],
  "evidence_facts": [{"claim": "可核對主張", "value": "數值或內容", "unit": "單位或不適用", "date": "日期或未知", "source": "來源標題或 URL"}],
  "analysis": [{"point": "分析觀點", "reasoning": "推理依據", "source": "來源標題或 URL"}],
  "claims_to_verify": [{"claim": "仍待核實的主張", "why": "待核實原因"}],
  "source_conflicts": [{"topic": "爭議主題", "conflict": "來源差異", "sources": ["來源 A", "來源 B"]}],
  "editorial_recommendations": [{"angle": "可供節目使用的角度", "visual_type": "data、comparison、timeline、process 或 evidence"}],
  "do_not_state_as_fact": [{"claim": "不能當成事實的主張", "reason": "原因"}],
  "alternative_scenarios": [{"scenario": "替代情境", "condition": "成立條件"}],
  "watchlist": [{"indicator": "後續觀察指標", "reason": "觀察原因"}]
}
請優先使用至少一項有來源依據的 evidence_facts；若來源尚未處理完成或資料不足，請如實回傳空陣列，不要編造。"""
