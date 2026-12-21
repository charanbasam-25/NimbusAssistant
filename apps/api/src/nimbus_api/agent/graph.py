"""M2 graph skeleton with the existing direct answer path behind a gate."""

from __future__ import annotations

import os
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Literal, TypedDict, cast

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from nimbus_api.access import Persona, persona_from_claims, tenant_from_claims
from nimbus_api.config import TenantConfig
from nimbus_api.pii import mask_pii

ExecutionMode = Literal["direct", "agentic"]


class AnswerState(TypedDict, total=False):
    query: str
    persona: Persona
    tenant_id: str
    passages: list[dict[str, Any]]
    result: dict[str, Any]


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


def execution_mode() -> ExecutionMode:
    value = os.getenv("MODE", "direct")
    if value not in {"direct", "agentic"}:
        raise ValueError("MODE must be direct or agentic")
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


DIRECT_GRAPH = build_direct_graph()


@contextmanager
def postgres_checkpointer(connection_string: str):
    """Create checkpoint tables and yield a saver for future thread-scoped graphs."""
    with PostgresSaver.from_conn_string(connection_string) as saver:
        saver.setup()
        yield saver
