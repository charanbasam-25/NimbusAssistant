"""Typed, fail-closed intent router; no retrieval or tool execution occurs here."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from nimbus_api import tracing
from nimbus_api.config import RouterVersion
from nimbus_api.guardrails import MAX_INPUT_CHARS, check_input
from nimbus_api.llm import ChatServiceError, chat_with_span, temporary_response_format
from nimbus_api.pii import mask_pii

logger = logging.getLogger(__name__)

Intent = Literal[
    "how_to",
    "troubleshoot",
    "feature_request",
    "ticket_status",
    "create_ticket",
    "out_of_scope",
]
PROMPT = Path(__file__).resolve().parents[1] / "prompts/router.v1.md"
PROMPTS = {"v1": PROMPT, "v2": PROMPT.with_name("router.v2.md")}
HISTORY_LIMIT = 6
HISTORY_ENTRY_CHARS = 2000


class RouterDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    intent: Intent
    needs_clarification: bool
    clarification_question: str | None
    standalone_query: str = Field(min_length=1, max_length=MAX_INPUT_CHARS)
    decline_reason: str | None = None

    @model_validator(mode="after")
    def check_consistency(self):
        question = self.clarification_question
        if question is not None and not question.strip():
            raise ValueError("Clarification question cannot be empty")
        if self.needs_clarification != bool(question and question.strip()):
            raise ValueError("Clarification flag and question disagree")
        if question is not None and len(question) > 240:
            raise ValueError("Clarification question is too long")
        if not check_input(self.standalone_query).allowed:
            raise ValueError("Standalone query fails input guardrails")
        return self


ROUTER_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "nimbus_router_v1",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "intent": {
                    "type": "string",
                    "enum": [
                        "how_to",
                        "troubleshoot",
                        "feature_request",
                        "ticket_status",
                        "create_ticket",
                        "out_of_scope",
                    ],
                },
                "needs_clarification": {"type": "boolean"},
                "clarification_question": {"type": ["string", "null"], "maxLength": 240},
                "standalone_query": {
                    "type": "string",
                    "minLength": 3,
                    "maxLength": MAX_INPUT_CHARS,
                },
                "decline_reason": {"type": ["string", "null"], "maxLength": 240},
            },
            "required": [
                "intent",
                "needs_clarification",
                "clarification_question",
                "standalone_query",
                "decline_reason",
            ],
            "additionalProperties": False,
        },
    },
}


@lru_cache(maxsize=8)
def router_prompt(product_name: str = "the product", version: RouterVersion = "v1") -> str:
    if version not in PROMPTS:
        raise ValueError("Unsupported router prompt version")
    return f"You route questions for {product_name} support.\n\n" + PROMPTS[version].read_text(
        encoding="utf-8"
    )


def _checked_text(text: str, *, max_chars: int = MAX_INPUT_CHARS) -> str:
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= max_chars:
        raise ValueError("Router input length is invalid")
    if not check_input(text, max_chars=max_chars).allowed:
        raise ValueError("Router input fails guardrails")
    return mask_pii(text).text


def route_query(
    llm,
    query: str,
    history: list[dict[str, str]] | None = None,
    *,
    product_name: str = "the product",
    version: RouterVersion = "v1",
    raise_unavailable: bool = False,
) -> RouterDecision:
    """Return a typed route from a masked query and bounded conversation history."""
    masked = _checked_text(query)
    recent = []
    for turn in (history or [])[-HISTORY_LIMIT:]:
        if not isinstance(turn, dict) or turn.get("role") not in {"user", "assistant"}:
            raise ValueError("Router history has an unsupported role")
        try:
            content = _checked_text(turn.get("content"), max_chars=HISTORY_ENTRY_CHARS)
        except ValueError:
            logger.warning("Dropped invalid router history entry")
            continue
        recent.append({"role": turn["role"], "content": content})
    payload = {"current_query": masked, "recent_turns": recent}
    normalized_query = " ".join(masked.lower().split())
    ticket_status_patterns = (
        r"\bstatus of my tickets?\b",
        r"\bcheck my tickets?\b",
        r"\bmy ticket status\b",
        r"\bwhat tickets do i have\b",
        r"\bticket\s+#\d+\s+status\b",
    )
    if any(re.search(pattern, normalized_query) for pattern in ticket_status_patterns):
        return RouterDecision(
            intent="ticket_status",
            needs_clarification=False,
            clarification_question=None,
            standalone_query=masked,
        )
    messages = [
        {"role": "system", "content": router_prompt(product_name, version)},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    try:
        try:
            raw_decision = chat_with_span(
                llm,
                messages,
                "llm.router",
                max_tokens=256,
                response_format=ROUTER_RESPONSE_FORMAT,
                temperature=0,
            )
        except TypeError as error:
            # ChatLLM exposes response_format as instance configuration and
            # fixes temperature at zero; keep compatibility with that interface.
            if "unexpected keyword argument" not in str(error):
                raise
            if hasattr(llm, "response_format"):
                with temporary_response_format(llm, ROUTER_RESPONSE_FORMAT):
                    raw_decision = chat_with_span(llm, messages, "llm.router", max_tokens=256)
            else:
                raw_decision = chat_with_span(llm, messages, "llm.router", max_tokens=256)
        raw_payload = json.loads(raw_decision)
        if isinstance(raw_payload, dict):
            raw_payload.setdefault("needs_clarification", False)
        if isinstance(raw_payload, dict) and raw_payload.get("clarification_question") in (
            None,
            "",
        ):
            raw_payload["clarification_question"] = None
            raw_payload["needs_clarification"] = False
        if isinstance(raw_payload, dict) and not recent:
            raw_payload["standalone_query"] = masked
        decision = RouterDecision.model_validate(raw_payload)
    except ValidationError as error:
        first_error = error.errors()[0] if error.errors() else {}
        field_path = ".".join(str(part) for part in first_error.get("loc", ()))
        logger.warning(
            "Router validation failed at %s (%s)",
            field_path or "unknown",
            first_error.get("type", "unknown"),
        )
        logger.warning("Router fallback to how_to: ValidationError")
        return RouterDecision(
            intent="how_to",
            needs_clarification=False,
            clarification_question=None,
            standalone_query=masked,
        )
    except (ChatServiceError, ValueError, TimeoutError, ConnectionError, OSError) as error:
        if raise_unavailable and not isinstance(error, ValueError):
            raise ChatServiceError("Router unavailable") from error
        logger.warning("Router fallback to how_to: %s", type(error).__name__)
        return RouterDecision(
            intent="how_to",
            needs_clarification=False,
            clarification_question=None,
            standalone_query=masked,
        )
    if decision.clarification_question is not None:
        question = mask_pii(decision.clarification_question).text
        if not check_input(question).allowed:
            decision = decision.model_copy(
                update={"needs_clarification": False, "clarification_question": None}
            )
        else:
            decision = decision.model_copy(update={"clarification_question": question})
    if decision.intent == "out_of_scope" and decision.needs_clarification:
        decision = decision.model_copy(
            update={"needs_clarification": False, "clarification_question": None}
        )
    # Rewriting is allowed only for a follow-up. A standalone first turn stays exact.
    if not recent and decision.standalone_query != masked:
        decision = decision.model_copy(update={"standalone_query": masked})
    elif recent:
        decision = decision.model_copy(
            update={"standalone_query": mask_pii(decision.standalone_query).text}
        )
        if version == "v2" and decision.needs_clarification and decision.standalone_query != masked:
            decision = decision.model_copy(
                update={"needs_clarification": False, "clarification_question": None}
            )
    return decision


class RouterState(TypedDict, total=False):
    query: str
    history: list[dict[str, str]]
    route: dict[str, Any]


@dataclass(frozen=True)
class RouterContext:
    llm: Any


def router_node(state: RouterState, runtime: Runtime[RouterContext]) -> RouterState:
    decision = route_query(runtime.context.llm, state["query"], state.get("history"))
    return {"route": decision.model_dump()}


def build_router_graph():
    graph = StateGraph(RouterState, context_schema=RouterContext)
    graph.add_node("router", tracing.node("router", router_node))
    graph.add_edge(START, "router")
    graph.add_edge("router", END)
    return graph.compile()
