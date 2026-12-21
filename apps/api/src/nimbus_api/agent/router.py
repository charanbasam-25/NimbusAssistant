"""Typed, fail-closed intent router; no retrieval or tool execution occurs here."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict, Field, model_validator

from nimbus_api.guardrails import MAX_INPUT_CHARS, check_input
from nimbus_api.pii import mask_pii

Intent = Literal[
    "how_to",
    "troubleshoot",
    "feature_request",
    "ticket_status",
    "create_ticket",
    "out_of_scope",
]
PROMPT = Path(__file__).resolve().parents[1] / "prompts/router.v1.md"


class RouterDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    intent: Intent
    needs_clarification: bool
    clarification_question: str | None
    standalone_query: str = Field(min_length=3, max_length=MAX_INPUT_CHARS)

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
                "clarification_question": {"type": ["string", "null"]},
                "standalone_query": {"type": "string"},
            },
            "required": [
                "intent",
                "needs_clarification",
                "clarification_question",
                "standalone_query",
            ],
            "additionalProperties": False,
        },
    },
}


@lru_cache(maxsize=1)
def router_prompt() -> str:
    return PROMPT.read_text(encoding="utf-8")


def _checked_text(text: str, *, min_length: int = 3) -> str:
    if not isinstance(text, str) or not min_length <= len(text.strip()) <= MAX_INPUT_CHARS:
        raise ValueError("Router input length is invalid")
    if not check_input(text).allowed:
        raise ValueError("Router input fails guardrails")
    return mask_pii(text).text


def route_query(llm, query: str, history: list[dict[str, str]] | None = None) -> RouterDecision:
    """Return a typed route from a masked query and bounded conversation history."""
    masked = _checked_text(query)
    recent = []
    for turn in (history or [])[-6:]:
        if not isinstance(turn, dict) or turn.get("role") not in {"user", "assistant"}:
            raise ValueError("Router history has an unsupported role")
        recent.append(
            {"role": turn["role"], "content": _checked_text(turn.get("content"), min_length=1)}
        )
    payload = {"current_query": masked, "recent_turns": recent}
    messages = [
        {"role": "system", "content": router_prompt()},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    try:
        decision = RouterDecision.model_validate_json(llm.chat(messages, max_tokens=256))
    except (ValueError, TypeError) as error:
        raise ValueError("Router returned an invalid decision") from error
    # Rewriting is allowed only for a follow-up. A standalone first turn stays exact.
    if not recent and decision.standalone_query != masked:
        decision = decision.model_copy(update={"standalone_query": masked})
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
    graph.add_node("router", router_node)
    graph.add_edge(START, "router")
    graph.add_edge("router", END)
    return graph.compile()
