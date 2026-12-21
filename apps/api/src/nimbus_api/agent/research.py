"""Bounded tool loop for evidence-backed research answers."""

from __future__ import annotations

import json
import logging
import time
import inspect
from functools import lru_cache
from pathlib import Path
from typing import Any

from nimbus_api.agent.tools import TOOL_SPECS, ToolContext, ToolResult, run_tool
from nimbus_api.llm import ToolCall, tool_result_message
from nimbus_api.llm import ChatServiceError
from nimbus_api.pii import mask_pii

MAX_STEPS = 6
MAX_TOKENS = 12_000
MAX_SECONDS = 30.0
logger = logging.getLogger(__name__)
PROMPT = Path(__file__).resolve().parents[1] / "prompts/research.v1.md"


@lru_cache(maxsize=1)
def research_prompt() -> str:
    return PROMPT.read_text(encoding="utf-8")

FINISH_SPEC = {
    "type": "function",
    "function": {
        "name": "finish",
        "description": "Return the answer and its evidence article IDs.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "answer": {"type": "string"},
                "citations": {"type": "array", "items": {"type": "string"}},
                "answer_found": {"type": "boolean"},
            },
            "required": ["answer", "citations", "answer_found"],
            "additionalProperties": False,
        },
    },
}


def _result(status: str, answer: str = "", sources: list[dict[str, str]] | None = None,
            answer_found: bool = False, reason: str | None = None,
            evidence_ids: list[str] | None = None,
            evidence_sources: list[dict[str, str]] | None = None,
            cited_document_ids: list[str] | None = None) -> dict[str, Any]:
    return {"status": status, "answer": answer, "sources": sources or [],
            "answer_found": answer_found, "reason": reason,
            "evidence_ids": evidence_ids or [], "evidence_sources": evidence_sources or [],
            "cited_document_ids": cited_document_ids or []}


def run_research(llm: Any, query: str, context: ToolContext) -> dict[str, Any]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": research_prompt()},
                                     {"role": "user", "content": query}]
    evidence_ids: set[str] = set()
    metadata: dict[str, dict[str, str]] = {}
    token_total = 0
    started = time.monotonic()
    corrected = False
    tools = [*TOOL_SPECS, FINISH_SPEC]

    initial_call = ToolCall("initial-search", "search_kb", {"query": query})
    initial_result: ToolResult = run_tool("search_kb", {"query": query}, context)
    if initial_result.ok:
        evidence_ids.update(initial_result.evidence_ids)
    initial_data = initial_result.data or {}
    if initial_result.ok:
        for item in initial_data.get("items", []):
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                metadata[item["id"]] = {
                    "id": item["id"], "source_path": str(item.get("source_path") or ""),
                    "title": str(item.get("title") or ""), "url": str(item.get("url") or ""),
                }
    initial_payload = json.dumps({"ok": initial_result.ok, "data": initial_result.data,
                                  "error": initial_result.error, "evidence_ids": initial_result.evidence_ids},
                                 ensure_ascii=False).replace("<", "&lt;").replace(">", "&gt;")
    messages.append({"role": "assistant", "content": None,
                     "tool_calls": [initial_call.as_api_call()]})
    messages.append(tool_result_message(initial_call, f"<retrieved>{initial_payload[:6000]}</retrieved>"))

    def output(status, answer="", sources=None, answer_found=False, reason=None):
        return _result(status, answer, sources, answer_found, reason,
                       sorted(evidence_ids), [metadata[item] for item in sorted(evidence_ids) if item in metadata],
                       [item["id"] for item in sources or [] if item.get("id")])

    for _ in range(MAX_STEPS - 1):
        if time.monotonic() - started >= MAX_SECONDS:
            return output("withheld", reason="30 second wall time budget exceeded")
        try:
            method = llm.chat_with_tools
            parameters = inspect.signature(method).parameters
            kwargs = {"max_tokens": 400, "tool_choice": "required"}
            if "temperature" in parameters:
                kwargs["temperature"] = 0
            if "timeout" in parameters:
                kwargs["timeout"] = 15
            elif hasattr(llm, "timeout"):
                llm.timeout = 15
            turn = method(messages, tools, **kwargs)
        except (ChatServiceError, TimeoutError, OSError):
            return output("withheld", reason="model unavailable")
        usage = getattr(llm, "usage", {}) or {}
        if isinstance(usage, dict) and isinstance(usage.get("total_tokens"), int):
            token_total += usage["total_tokens"]
        else:
            token_total += sum(len(str(message.get("content") or "")) for message in messages) // 4
        if token_total > MAX_TOKENS:
            return output("withheld", reason="12,000 token budget exceeded")
        messages.append(turn.assistant_message())
        rejected_finish = False
        finish_seen = False
        terminal_result = None
        processed = 0
        for call in turn.tool_calls:
            if processed >= 3 or finish_seen:
                messages.append(tool_result_message(call, "ignored"))
                continue
            processed += 1
            if call.name == "finish":
                finish_seen = True
                args = call.arguments
                cites = args.get("citations")
                correction = "Correction: cite only article IDs present in retrieved evidence. Call finish again."
                if (not isinstance(args.get("answer"), str) or not isinstance(cites, list)
                        or not all(isinstance(item, str) for item in cites)
                        or not isinstance(args.get("answer_found"), bool)):
                    invalid = ["invalid finish arguments"]
                else:
                    invalid = [cite for cite in cites if cite not in evidence_ids or not metadata.get(cite, {}).get("title") or not metadata.get(cite, {}).get("url")]
                    if args["answer_found"] and not cites:
                        invalid.append("citation required")
                if invalid:
                    if corrected:
                        messages.append(tool_result_message(call, correction))
                        terminal_result = _result("withheld", reason="finish cited unseen evidence")
                        continue
                    corrected = True
                    messages.append(tool_result_message(call, correction))
                    rejected_finish = True
                    continue
                messages.append(tool_result_message(call, "Finish accepted."))
                if not args["answer_found"]:
                    terminal_result = _result("abstained", answer=mask_pii(args["answer"]).text, answer_found=False)
                else:
                    terminal_result = _result("answered", mask_pii(args["answer"]).text,
                                              [{**metadata[c], "source_path": metadata[c].get("source_path", "")}
                                               for c in dict.fromkeys(cites)], True)
                continue
            result: ToolResult = run_tool(call.name, call.arguments, context)
            if result.ok:
                evidence_ids.update(result.evidence_ids)
            data = result.data or {}
            if call.name in {"search_kb", "check_known_issues"} and result.ok:
                for item in data.get("items", []):
                    if isinstance(item, dict) and isinstance(item.get("id"), str):
                        metadata[item["id"]] = {"id": item["id"], "source_path": str(item.get("source_path") or ""),
                                                 "title": str(item.get("title") or ""), "url": str(item.get("url") or "")}
            if call.name == "read_article" and result.ok:
                for article_id in result.evidence_ids:
                    metadata[article_id] = {"id": article_id, "source_path": str(data.get("source_path") or ""),
                                            "title": str(data.get("title") or ""), "url": str(data.get("url") or "")}
            if call.name == "read_article" and result.ok:
                result.data.setdefault("id", str(call.arguments.get("article_id", "")))
            payload = json.dumps({"ok": result.ok, "data": result.data, "error": result.error,
                                  "evidence_ids": result.evidence_ids}, ensure_ascii=False).replace("<", "&lt;").replace(">", "&gt;")
            messages.append(tool_result_message(call, f"<retrieved>{payload[:6000]}</retrieved>"))
        if terminal_result is not None:
            return output(terminal_result["status"], terminal_result["answer"], terminal_result["sources"],
                          terminal_result["answer_found"], terminal_result["reason"])
        if rejected_finish:
            continue
    return output("withheld", reason="6 step limit reached")
