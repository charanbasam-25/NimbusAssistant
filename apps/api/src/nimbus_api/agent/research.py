"""Bounded tool loop for evidence-backed research answers."""

from __future__ import annotations

import json
import time
from typing import Any

from nimbus_api.agent.tools import TOOL_SPECS, ToolContext, ToolResult, run_tool
from nimbus_api.llm import tool_result_message

MAX_STEPS = 6
MAX_TOKENS = 12_000
MAX_SECONDS = 20.0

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
            answer_found: bool = False, reason: str | None = None) -> dict[str, Any]:
    return {"status": status, "answer": answer, "sources": sources or [],
            "answer_found": answer_found, "reason": reason}


def run_research(llm: Any, query: str, context: ToolContext) -> dict[str, Any]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": "Search before answering. Use tools for evidence."},
                                     {"role": "user", "content": query}]
    evidence_ids: set[str] = set()
    metadata: dict[str, dict[str, str]] = {}
    token_total = 0
    started = time.monotonic()
    corrected = False
    tools = [*TOOL_SPECS, FINISH_SPEC]
    for _ in range(MAX_STEPS):
        if time.monotonic() - started >= MAX_SECONDS:
            return _result("withheld", reason="20 second wall time budget exceeded")
        turn = llm.chat_with_tools(messages, tools, max_tokens=400, tool_choice="required")
        usage = getattr(llm, "usage", {}) or {}
        token_total += usage.get("total_tokens", 0) if isinstance(usage, dict) else 0
        if token_total > MAX_TOKENS:
            return _result("withheld", reason="12,000 token budget exceeded")
        messages.append(turn.assistant_message())
        for call in turn.tool_calls:
            if call.name == "finish":
                args = call.arguments
                cites = args.get("citations")
                if (not isinstance(args.get("answer"), str) or not isinstance(cites, list)
                        or not all(isinstance(item, str) for item in cites)
                        or not isinstance(args.get("answer_found"), bool)):
                    return _result("withheld", reason="invalid finish arguments")
                invalid = [cite for cite in cites if cite not in evidence_ids]
                if invalid:
                    if corrected:
                        return _result("withheld", reason="finish cited unseen evidence")
                    corrected = True
                    messages.append({"role": "user", "content": "Correction: cite only article IDs present in retrieved evidence. Call finish again."})
                    continue
                if not args["answer_found"]:
                    return _result("abstained", answer=args["answer"], answer_found=False)
                return _result("answered", args["answer"], [metadata[c] for c in dict.fromkeys(cites)], True)
            result: ToolResult = run_tool(call.name, call.arguments, context)
            evidence_ids.update(result.evidence_ids)
            data = result.data or {}
            if call.name == "search_kb" and result.ok:
                for item in data.get("items", []):
                    if isinstance(item, dict) and isinstance(item.get("id"), str):
                        metadata[item["id"]] = {"id": item["id"], "title": str(item.get("title") or ""), "url": str(item.get("url") or "")}
            if call.name == "read_article" and result.ok:
                for article_id in result.evidence_ids:
                    metadata[article_id] = {"id": article_id, "title": str(data.get("title") or ""), "url": str(data.get("url") or "")}
            payload = json.dumps({"ok": result.ok, "data": result.data, "error": result.error,
                                  "evidence_ids": result.evidence_ids}, ensure_ascii=False)
            messages.append(tool_result_message(call, f"<retrieved>{payload}</retrieved>"))
    return _result("withheld", reason="6 step limit reached")
