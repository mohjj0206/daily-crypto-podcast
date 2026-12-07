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
        parsed_auth = json.loads(auth_json)
        if not isinstance(parsed_auth, dict):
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
