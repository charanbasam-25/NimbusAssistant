"""M2 graph skeleton with the existing direct answer path behind a gate."""

from __future__ import annotations

import os
import logging
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Literal, TypedDict, cast

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from nimbus_api.access import Persona, persona_from_claims, tenant_from_claims
from nimbus_api.agent.router import route_query
from nimbus_api.agent.research import run_research
from nimbus_api.agent.tools import ToolContext
from nimbus_api.config import TenantConfig
from nimbus_api.pii import mask_pii

ExecutionMode = Literal["direct", "agentic", "cascade"]
logger = logging.getLogger(__name__)


class AnswerState(TypedDict, total=False):
    query: str
    persona: Persona
    tenant_id: str
    passages: list[dict[str, Any]]
    result: dict[str, Any]
    intent: str
    status: str


@dataclass(frozen=True)
class AnswerContext:
    """Per-request services stay outside checkpointed graph state."""

    raw_query: str
    claims: dict[str, Any] | None
    connection: Any
    llm: Any
    validate_query: Callable[[str], None]
    resolve_config: Callable[[str], TenantConfig]
    retrieve: Callable[..., list[dict[str, Any]]]
    generate: Callable[..., dict[str, Any]]
    router_llm: Any | None = None


def execution_mode() -> ExecutionMode:
    value = os.getenv("MODE", "direct")
    if value not in {"direct", "agentic", "cascade"}:
        raise ValueError("MODE must be direct, agentic, or cascade")
    return cast(ExecutionMode, value)


def gate(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    context = runtime.context
    raw_query = context.raw_query
    context.validate_query(raw_query)
    persona = persona_from_claims(context.claims)
    tenant_id = tenant_from_claims(context.claims)
    context.resolve_config(tenant_id)
    return {"query": mask_pii(raw_query).text, "persona": persona, "tenant_id": tenant_id}


def retrieve(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    context = runtime.context
    config = context.resolve_config(state["tenant_id"])
    return {
        "passages": context.retrieve(
            context.connection, state["query"], state["persona"], state["tenant_id"], config
        )
    }


def respond(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    context = runtime.context
    config = context.resolve_config(state["tenant_id"])
    return {
        "result": context.generate(
            context.llm,
            state["query"],
            state["passages"],
            state["persona"],
            config.prompts.answer,
            config.retrieval.answer_max_tokens,
        )
    }


def build_direct_graph(*, checkpointer=None):
    graph = StateGraph(AnswerState, context_schema=AnswerContext)
    graph.add_node("gate", gate)
    graph.add_node("retrieve", retrieve)
    graph.add_node("respond", respond)
    graph.add_edge(START, "gate")
    graph.add_edge("gate", "retrieve")
    graph.add_edge("retrieve", "respond")
    graph.add_edge("respond", END)
    return graph.compile(checkpointer=checkpointer)


def agentic_router(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    try:
        context = runtime.context
        config = context.resolve_config(state["tenant_id"])
        decision = route_query(
            context.router_llm or context.llm,
            state["query"],
            product_name=config.product_name,
        )
        intent = "needs_clarification" if decision.needs_clarification else decision.intent
        result = {"clarification_question": decision.clarification_question} if decision.needs_clarification else {}
        return {"intent": intent, "query": decision.standalone_query, "result": result}
    except Exception as error:
        logger.warning("Agent router failed: %s", type(error).__name__)
        return {"intent": "withheld", "status": "withheld", "result": _agentic_error()}


def agentic_research(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    try:
        context = runtime.context
        config = context.resolve_config(state["tenant_id"])
        tool_context = ToolContext(context.connection, state["tenant_id"], state["persona"], config)
        result = run_research(context.llm, state["query"], tool_context)
        return {"result": result, "status": result["status"]}
    except Exception as error:
        logger.warning("Agent research failed: %s", type(error).__name__)
        return {"result": _agentic_error(), "status": "withheld"}


def _agentic_error() -> dict[str, Any]:
    return {"status": "withheld", "answer": "I can’t complete that request right now.",
            "sources": [], "answer_found": False, "reason": "agent unavailable"}


def _fixed_reply(answer: str, status: str = "answered"):
    def node(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
        result = {"status": status, "answer": answer, "sources": [], "answer_found": True, "reason": None}
        return {"result": result, "status": status}
    return node


def _clarification(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    answer = (state.get("result") or {}).get("clarification_question") or "Could you share a bit more detail?"
    result = {"status": "answered", "answer": answer, "sources": [], "answer_found": False, "reason": None}
    return {"result": result, "status": "answered"}


def _ticket_form(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    return _fixed_reply("Please use the ticket form at /tickets/new.")(state, runtime)


def _intent_target(state: AnswerState) -> str:
    if state.get("intent") == "withheld":
        return "agent_error"
    intent = state.get("intent")
    if intent in {"how_to", "troubleshoot"}:
        return "research"
    return intent if intent in {"out_of_scope", "ticket_status", "create_ticket", "feature_request", "needs_clarification"} else "out_of_scope"


def build_agentic_graph(*, checkpointer=None):
    graph = StateGraph(AnswerState, context_schema=AnswerContext)
    graph.add_node("gate", gate)
    graph.add_node("router", agentic_router)
    graph.add_node("research", agentic_research)
    graph.add_node("out_of_scope", lambda state, runtime: state.get("result") if state.get("intent") == "withheld" else _fixed_reply("I can only help with questions about this product.", "withheld")(state, runtime))
    graph.add_node("ticket_status", _fixed_reply("Please open My Tickets to see your ticket status."))
    graph.add_node("create_ticket", _ticket_form)
    graph.add_node("feature_request", _ticket_form)
    graph.add_node("needs_clarification", _clarification)
    graph.add_node("agent_error", lambda state, runtime: {"result": _agentic_error(), "status": "withheld"})
    graph.add_edge(START, "gate")
    graph.add_edge("gate", "router")
    graph.add_conditional_edges("router", _intent_target, {
        "research": "research", "out_of_scope": "out_of_scope", "ticket_status": "ticket_status",
        "create_ticket": "create_ticket", "feature_request": "feature_request",
        "needs_clarification": "needs_clarification", "agent_error": "agent_error",
    })
    for name in ("research", "out_of_scope", "ticket_status", "create_ticket", "feature_request", "needs_clarification", "agent_error"):
        graph.add_edge(name, END)
    return graph.compile(checkpointer=checkpointer)


def _cascade_research(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    context = runtime.context
    config = context.resolve_config(state["tenant_id"])
    tool_context = ToolContext(context.connection, state["tenant_id"], state["persona"], config)
    result = run_research(context.llm, state["query"], tool_context)
    return {"result": {**result, "fallback": True}, "status": result["status"]}


def build_cascade_graph(*, checkpointer=None):
    graph = StateGraph(AnswerState, context_schema=AnswerContext)
    graph.add_node("gate", gate)
    graph.add_node("retrieve", retrieve)
    graph.add_node("respond", respond)
    graph.add_node("research", _cascade_research)
    graph.add_edge(START, "gate")
    graph.add_edge("gate", "retrieve")
    graph.add_edge("retrieve", "respond")
    graph.add_conditional_edges("respond", lambda state: "end" if state.get("result", {}).get("status") == "answered" else "research",
                                {"end": END, "research": "research"})
    graph.add_edge("research", END)
    return graph.compile(checkpointer=checkpointer)


DIRECT_GRAPH = build_direct_graph()
AGENTIC_GRAPH = build_agentic_graph()
CASCADE_GRAPH = build_cascade_graph()


@contextmanager
def postgres_checkpointer(connection_string: str):
    """Create checkpoint tables and yield a saver for future thread-scoped graphs."""
    with PostgresSaver.from_conn_string(connection_string) as saver:
        saver.setup()
        yield saver
