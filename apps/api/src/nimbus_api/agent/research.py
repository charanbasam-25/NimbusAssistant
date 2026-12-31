"""Bounded tool loop for evidence-backed research answers."""

from __future__ import annotations

import inspect
import json
import logging
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from nimbus_api.agent.tools import TOOL_SPECS, ToolContext, ToolResult, run_tool
from nimbus_api.llm import ChatServiceError, ToolCall, chat_with_tools_span, tool_result_message
from nimbus_api.pii import mask_pii

MAX_STEPS = 6
MAX_TOKENS = 12_000
MAX_SECONDS = 30.0
logger = logging.getLogger(__name__)
PROMPT = Path(__file__).resolve().parents[1] / "prompts/research.v1.md"
ABSTAIN_TEXT = "I couldn't find this in the help center. You can contact support or open a ticket."
QUOTE_ERROR = (
    "Quotes must be copied word for word from the cited articles, or set answer_found=false."
)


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
                "support_quotes": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 20, "maxLength": 300},
                    "maxItems": 4,
                },
            },
            "required": ["answer", "citations", "answer_found", "support_quotes"],
            "additionalProperties": False,
        },
    },
}


def _result(
    status: str,
    answer: str = "",
    sources: list[dict[str, str]] | None = None,
    answer_found: bool = False,
    reason: str | None = None,
    evidence_ids: list[str] | None = None,
    evidence_sources: list[dict[str, str]] | None = None,
    cited_document_ids: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "answer": answer,
        "sources": sources or [],
        "answer_found": answer_found,
        "reason": reason,
        "evidence_ids": evidence_ids or [],
        "evidence_sources": evidence_sources or [],
        "cited_document_ids": cited_document_ids or [],
        "quotes_verified": 0,
    }


def run_research(llm: Any, query: str, context: ToolContext) -> dict[str, Any]:
    raise_unavailable = getattr(context, "raise_unavailable", False)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": research_prompt()},
        {"role": "user", "content": query},
    ]
    evidence_ids: set[str] = set()
    metadata: dict[str, dict[str, str]] = {}
    retrieved_text: dict[str, list[str]] = {}
    token_total = 0
    steps = tool_calls = 0
    started = time.monotonic()
    corrected = False
    tools = [*TOOL_SPECS, FINISH_SPEC]

    initial_call = ToolCall("initial-search", "search_kb", {"query": query})
    initial_result: ToolResult = run_tool("search_kb", {"query": query}, context)
    if raise_unavailable and initial_result.error == "search unavailable":
        raise ChatServiceError("Retrieval unavailable")
    if initial_result.ok:
        evidence_ids.update(initial_result.evidence_ids)
    initial_data = initial_result.data or {}
    if initial_result.ok:
        for item in initial_data.get("items", []):
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                metadata[item["id"]] = {
                    "id": item["id"],
                    "source_path": str(item.get("source_path") or ""),
                    "title": str(item.get("title") or ""),
                    "url": str(item.get("url") or ""),
                }
                if isinstance(item.get("snippet"), str):
                    retrieved_text.setdefault(item["id"], []).append(item["snippet"])
    initial_payload = (
        json.dumps(
            {
                "ok": initial_result.ok,
                "data": initial_result.data,
                "error": initial_result.error,
                "evidence_ids": initial_result.evidence_ids,
            },
            ensure_ascii=False,
        )
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    messages.append(
        {"role": "assistant", "content": None, "tool_calls": [initial_call.as_api_call()]}
    )
    messages.append(
        tool_result_message(initial_call, f"<retrieved>{initial_payload[:6000]}</retrieved>")
    )

    def output(status, answer="", sources=None, answer_found=False, reason=None, quotes_verified=0):
        value = _result(
            status,
            answer,
            sources,
            answer_found,
            reason,
            sorted(evidence_ids),
            [metadata[item] for item in sorted(evidence_ids) if item in metadata],
            [item["id"] for item in sources or [] if item.get("id")],
        )
        value["quotes_verified"] = quotes_verified
        value.update(steps=steps, tool_calls=tool_calls)
        return value

    for _ in range(MAX_STEPS - 1):
        for max_tokens in (400, 900):
            if time.monotonic() - started >= MAX_SECONDS:
                return output("withheld", reason="30 second wall time budget exceeded")
            steps += 1
            try:
                kwargs = {"max_tokens": max_tokens, "tool_choice": "required"}
                method = llm.chat_with_tools
                parameters = inspect.signature(method).parameters
                if "temperature" in parameters:
                    kwargs["temperature"] = 0
                if "timeout" in parameters:
                    kwargs["timeout"] = 15
                elif hasattr(llm, "timeout"):
                    llm.timeout = 15
                turn = chat_with_tools_span(llm, messages, tools, "llm.research", **kwargs)
                truncated = turn.finish_reason == "length"
            except (ChatServiceError, TimeoutError, OSError) as error:
                truncated = (
                    isinstance(error, ChatServiceError)
                    and getattr(llm, "finish_reason", None) == "length"
                )
                if not truncated:
                    return output("withheld", reason="model unavailable")
            usage = getattr(llm, "usage", {}) or {}
            if isinstance(usage, dict) and isinstance(usage.get("total_tokens"), int):
                token_total += usage["total_tokens"]
            else:
                token_total += (
                    sum(len(str(message.get("content") or "")) for message in messages) // 4
                )
            if token_total > MAX_TOKENS:
                return output("withheld", reason="12,000 token budget exceeded")
            if not truncated:
                break
        else:
            return output("withheld", reason="truncated")
        tool_calls += len(turn.tool_calls)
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
                if (
                    not isinstance(args.get("answer"), str)
                    or not isinstance(cites, list)
                    or not all(isinstance(item, str) for item in cites)
                    or not isinstance(args.get("answer_found"), bool)
                    or not isinstance(args.get("support_quotes"), list)
                    or len(args.get("support_quotes", [])) > 4
                    or not all(
                        isinstance(q, str) and 20 <= len(q) <= 300
                        for q in args.get("support_quotes", [])
                    )
                ):
                    invalid = ["invalid finish arguments"]
                else:
                    invalid = [
                        cite
                        for cite in cites
                        if cite not in evidence_ids
                        or not metadata.get(cite, {}).get("title")
                        or not metadata.get(cite, {}).get("url")
                    ]
                    if args["answer_found"] and not cites:
                        invalid.append("citation required")
                    norm = lambda value: re.sub(r"\s+", " ", value).strip().casefold()
                    verified = [
                        q
                        for q in args["support_quotes"]
                        if any(
                            norm(q) in norm(text)
                            for cite in cites
                            for text in retrieved_text.get(cite, [])
                        )
                    ]
                    if args["answer_found"] and not verified:
                        invalid.append("unsupported quote")
                if invalid:
                    if corrected:
                        messages.append(
                            tool_result_message(
                                call, QUOTE_ERROR if "unsupported quote" in invalid else correction
                            )
                        )
                        terminal_result = _result(
                            "abstained", answer=ABSTAIN_TEXT, reason="unsupported"
                        )
                        continue
                    corrected = True
                    messages.append(
                        tool_result_message(
                            call, QUOTE_ERROR if "unsupported quote" in invalid else correction
                        )
                    )
                    rejected_finish = True
                    continue
                messages.append(tool_result_message(call, "Finish accepted."))
                if not args["answer_found"]:
                    terminal_result = _result("abstained", answer=ABSTAIN_TEXT, answer_found=False)
                else:
                    terminal_result = _result(
                        "answered",
                        mask_pii(args["answer"]).text,
                        [
                            {**metadata[c], "source_path": metadata[c].get("source_path", "")}
                            for c in dict.fromkeys(cites)
                        ],
                        True,
                    )
                    terminal_result["quotes_verified"] = len(verified)
                continue
            result: ToolResult = run_tool(call.name, call.arguments, context)
            if raise_unavailable and result.error in {"search unavailable", "article unavailable"}:
                raise ChatServiceError("Retrieval unavailable")
            if result.ok:
                evidence_ids.update(result.evidence_ids)
            data = result.data or {}
            if call.name in {"search_kb", "check_known_issues"} and result.ok:
                for item in data.get("items", []):
                    if isinstance(item, dict) and isinstance(item.get("id"), str):
                        metadata[item["id"]] = {
                            "id": item["id"],
                            "source_path": str(item.get("source_path") or ""),
                            "title": str(item.get("title") or ""),
                            "url": str(item.get("url") or ""),
                        }
                        if call.name == "search_kb" and isinstance(item.get("snippet"), str):
                            retrieved_text.setdefault(item["id"], []).append(item["snippet"])
            if call.name == "read_article" and result.ok:
                for article_id in result.evidence_ids:
                    if isinstance(data.get("text"), str):
                        retrieved_text.setdefault(article_id, []).append(data["text"])
                    metadata[article_id] = {
                        "id": article_id,
                        "source_path": str(data.get("source_path") or ""),
                        "title": str(data.get("title") or ""),
                        "url": str(data.get("url") or ""),
                    }
            if call.name == "read_article" and result.ok:
                result.data.setdefault("id", str(call.arguments.get("article_id", "")))
            payload = (
                json.dumps(
                    {
                        "ok": result.ok,
                        "data": result.data,
                        "error": result.error,
                        "evidence_ids": result.evidence_ids,
                    },
                    ensure_ascii=False,
                )
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
            messages.append(tool_result_message(call, f"<retrieved>{payload[:6000]}</retrieved>"))
        if terminal_result is not None:
            return output(
                terminal_result["status"],
                terminal_result["answer"],
                terminal_result["sources"],
                terminal_result["answer_found"],
                terminal_result["reason"],
                terminal_result.get("quotes_verified", 0),
            )
        if rejected_finish:
            continue
    return output("withheld", reason="6 step limit reached")
