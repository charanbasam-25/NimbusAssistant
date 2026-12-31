"""M2 graph skeleton with the existing direct answer path behind a gate."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from contextvars import copy_context
from copy import copy
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal, TypedDict, cast
from uuid import UUID

from fastapi import HTTPException
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt
from opentelemetry import trace

from nimbus_api import ticket_assist, tickets, tracing
from nimbus_api.access import DEFAULT_TENANT, Persona, persona_from_claims, tenant_from_claims
from nimbus_api.agent import approval
from nimbus_api.agent.policy import REPLIES, policy_decline
from nimbus_api.agent.research import run_research
from nimbus_api.agent.router import HISTORY_ENTRY_CHARS, HISTORY_LIMIT, route_query
from nimbus_api.agent.ticket import (
    CANCEL_TICKET,
    RESUME_TICKET,
    TICKET_REQUEST_PREFIX,
    WITHHELD_REPLY,
    is_field_reply,
    run_hybrid_ticket,
    run_single_ticket,
    run_ticket_agent,
)
from nimbus_api.agent.tools import _TICKET_TOOLS, _TOOLS, ToolContext, run_tool, utc_now
from nimbus_api.config import TenantConfig
from nimbus_api.llm import ChatServiceError
from nimbus_api.pii import mask_pii
from nimbus_api.tickets import TicketOwner

ExecutionMode = Literal["direct", "agentic", "cascade"]
logger = logging.getLogger(__name__)


class AnswerState(TypedDict, total=False):
    query: str
    answer_flow: ExecutionMode
    turn_query: str
    history: list[dict[str, str]]
    persona: Persona
    tenant_id: str
    passages: list[dict[str, Any]]
    result: dict[str, Any]
    speculation: dict[str, Any]
    intent: str
    router_intent: str | None
    status: str
    research_summary: dict[str, Any]
    pending_approval: dict[str, Any] | None
    approval_result: dict[str, Any]
    ticket_offer_accepted: bool
    ticket_conversation: dict[str, Any]
    ticket_pause_notice: bool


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
    ticket_owner: TicketOwner | None = None
    ticket_store: Any | None = None
    ticket_status_filters: dict[str, Any] | None = None
    known_issue_lookup: Callable[..., Any] | None = None
    continue_after_known_issue: bool = False
    approval_clock: Callable[[], datetime] = utc_now
    # A trusted caller can scope public guest retrieval to a specific product.
    guest_tenant: str | None = DEFAULT_TENANT
    resolve_flow: Callable[[TenantConfig], ExecutionMode] | None = None
    raise_unavailable: bool = False


def execution_mode(config: TenantConfig) -> ExecutionMode:
    value = os.getenv("MODE", config.answer_flow)
    if value not in {"direct", "agentic", "cascade"}:
        raise ValueError("MODE must be direct, agentic, or cascade")
    return cast(ExecutionMode, value)


def gate(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    context = runtime.context
    raw_query = context.raw_query
    context.validate_query(raw_query)
    persona = persona_from_claims(context.claims)
    tenant_id = (
        context.guest_tenant
        if context.claims is None and context.guest_tenant
        else tenant_from_claims(context.claims)
    )
    config = context.resolve_config(tenant_id)
    update: AnswerState = {
        "query": mask_pii(raw_query).text,
        "persona": persona,
        "tenant_id": tenant_id,
    }
    if context.resolve_flow is not None:
        update["answer_flow"] = context.resolve_flow(config)
    return update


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
            config.retrieval.answer_prompt,
        )
    }


def build_direct_graph(*, checkpointer=None):
    graph = StateGraph(AnswerState, context_schema=AnswerContext)
    graph.add_node("gate", tracing.node("gate", gate))
    graph.add_node("retrieve", tracing.node("retrieve", retrieve))
    graph.add_node("respond", tracing.node("respond", respond))
    graph.add_edge(START, "gate")
    graph.add_edge("gate", "retrieve")
    graph.add_edge("retrieve", "respond")
    graph.add_edge("respond", END)
    return graph.compile(checkpointer=checkpointer)


def _start_step(node):
    try:
        writer = get_stream_writer()
    except RuntimeError:
        return
    writer({"node": node})


def _agentic_gate(
    state: AnswerState, runtime: Runtime[AnswerContext], config: RunnableConfig
) -> AnswerState:
    _start_step("gate")
    update = gate(state, runtime)
    update["router_intent"] = None
    update["ticket_pause_notice"] = False
    update["speculation"] = {"speculative": "skipped", "wasted_answer_tokens": 0}
    owner = _verified_owner(runtime.context)
    thread = config.get("configurable", {}).get("thread_id", "")
    if owner and _owns_thread(owner, thread):
        # Keep the original input across router rewrites and interrupted turns.
        # Ticket verification codes can be too short for the general PII masker.
        try:
            update["turn_query"] = ticket_assist.masked_issue(runtime.context.raw_query)
        except HTTPException:
            update["turn_query"] = "[SECRET]"
    return update


def _remember_turn(
    state: AnswerState, runtime: Runtime[AnswerContext], config: RunnableConfig
) -> AnswerState:
    result = {**state["result"], **state.get("speculation", {})}
    if state.get("ticket_pause_notice"):
        result["answer"] += (
            "\n\nYour ticket isn't finished. Say “continue my ticket” to pick it up."
        )
    update: AnswerState = {"result": result} if "speculation" in state else {}
    owner = _verified_owner(runtime.context)
    thread = config.get("configurable", {}).get("thread_id", "")
    if "turn_query" not in state or not owner or not _owns_thread(owner, thread):
        return update
    reply = result.get("answer") or result.get("reply")
    history = list(state.get("history", []))
    for role, content in (("user", state["turn_query"]), ("assistant", reply)):
        if content:
            history.append({"role": role, "content": mask_pii(content).text[:HISTORY_ENTRY_CHARS]})
    return {**update, "history": history[-HISTORY_LIMIT:]}


def _direct_step(state: AnswerState, runtime: Runtime[AnswerContext]) -> dict[str, Any]:
    return respond({**state, **retrieve(state, runtime)}, runtime)["result"]


def _normalized_query(query: str) -> str:
    return " ".join(query.casefold().split())


def _answer_tokens(usage: dict[str, int]) -> int:
    return usage.get(
        "total_tokens", usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)
    )


def _speculative_direct(state: AnswerState, runtime: Runtime[AnswerContext]):
    router_span = trace.get_current_span()
    parent_context = getattr(router_span, "parent", None)
    with tracing.span("speculative_direct", "CHAIN", parent_context=parent_context):
        return _run_speculative_direct(state, runtime)


def _run_speculative_direct(state: AnswerState, runtime: Runtime[AnswerContext]):
    context = runtime.context
    # Roll back a failed lookup before the routed path reuses the connection.
    transaction = getattr(context.connection, "transaction", nullcontext)
    try:
        with transaction():
            passages = retrieve(state, runtime)
    except Exception as error:  # noqa: BLE001 — Speculation must not interrupt the main request.
        logger.warning("Speculative lookup failed: %s", type(error).__name__)
        return None, 0
    try:
        answer = respond({**state, **passages}, runtime)["result"]
        if answer["status"] not in {"answered", "abstained", "withheld"}:
            raise ValueError("Invalid direct answer status")
        return answer, _answer_tokens(answer.get("usage") or {})
    except Exception as error:  # noqa: BLE001 — Speculation must not interrupt the main request.
        logger.warning("Speculative generation failed: %s", type(error).__name__)
        return None, _answer_tokens(getattr(context.llm, "usage", {}) or {})


def agentic_router(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    _start_step("router")
    speculation = {"speculative": "skipped", "wasted_answer_tokens": 0}
    try:
        context = runtime.context
        config = context.resolve_config(state["tenant_id"])
        query = state["query"]
        history = state.get("history") if _verified_owner(context) else None
        conversation = state.get("ticket_conversation", {})
        question = conversation.get("last_question")
        switching = question or state.get("status") == "known_issue"
        router = context.router_llm or context.llm
        options = {
            "history": history,
            "product_name": config.product_name,
            "version": config.prompts.router,
        }
        if context.raise_unavailable:
            options["raise_unavailable"] = True
        direct = None
        if (
            switching
            or state.get("history")
            or policy_decline(context.raw_query)
            or policy_decline(query)
        ):
            decision = route_query(router, query, **options)
        else:
            # Chat clients keep mutable usage, finish reason and response format per call.
            if router is context.llm:
                router = copy(router)
            speculation["speculative"] = "discarded"
            with ThreadPoolExecutor(max_workers=2) as pool:
                route = pool.submit(copy_context().run, route_query, router, query, **options)
                answer = pool.submit(copy_context().run, _speculative_direct, state, runtime)
                direct, speculation["wasted_answer_tokens"] = answer.result()
                decision = route.result()
        intent = "needs_clarification" if decision.needs_clarification else decision.intent
        if switching:
            if intent in {"create_ticket", "feature_request", "needs_clarification"}:
                # A field answer must retain the user's words, not the router's rewrite.
                return {
                    "intent": "create_ticket",
                    "router_intent": intent,
                    "query": query,
                    "speculation": speculation,
                }
            if intent in {"how_to", "troubleshoot", "ticket_status", "out_of_scope"}:
                return {
                    "intent": intent,
                    "router_intent": intent,
                    "query": decision.standalone_query,
                    "result": {},
                    "speculation": speculation,
                    "ticket_pause_notice": True,
                    "ticket_conversation": {
                        **conversation,
                        "last_question": None,
                        "paused_question": question or (None, "known_issue"),
                        "paused_reply": state["result"]["answer"],
                    },
                }
        result = (
            {"clarification_question": decision.clarification_question}
            if decision.needs_clarification
            else {}
        )
        if (
            direct is not None
            and intent in {"how_to", "troubleshoot"}
            and _normalized_query(decision.standalone_query) == _normalized_query(query)
        ):
            speculation = {"speculative": "used", "wasted_answer_tokens": 0}
            result = direct
        return {
            "intent": intent,
            "router_intent": intent,
            "query": decision.standalone_query,
            "result": result,
            "speculation": speculation,
        }
    except Exception as error:
        if runtime.context.raise_unavailable and isinstance(error, ChatServiceError):
            raise
        logger.warning("Agent router failed: %s", type(error).__name__)
        return {
            "intent": "withheld",
            "status": "withheld",
            "result": _agentic_error(),
            "speculation": speculation,
        }


def agentic_research(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    _start_step("research")
    fallback = False
    speculation = state.get("speculation", {})
    try:
        direct = (
            state["result"]
            if speculation.get("speculative") == "used"
            else _direct_step(state, runtime)
        )
        if direct["status"] == "answered":
            return {
                "result": {**direct, **speculation, "answer_path": "direct", "fallback": False},
                "status": "answered",
            }
        fallback = True
        result = {**_cascade_research(state, runtime)["result"], **speculation}
        if result["status"] == "abstained":
            summary = {"query": state["query"], "result": result}
            result = {
                **result,
                "answer": "I couldn't find a verified answer. Would you like to open a ticket?",
            }
            return {"result": result, "status": "abstained", "research_summary": summary}
        return {"result": result, "status": result["status"]}
    except Exception as error:
        if runtime.context.raise_unavailable and (
            isinstance(error, ChatServiceError)
            or isinstance(error, HTTPException)
            and error.status_code == 503
        ):
            raise
        logger.warning("Agent research failed: %s", type(error).__name__)
        return {
            "result": {**_agentic_error(), **speculation, "fallback": fallback},
            "status": "withheld",
        }


def _agentic_error() -> dict[str, Any]:
    return {
        "status": "withheld",
        "answer": "I can’t complete that request right now.",
        "sources": [],
        "answer_found": False,
        "reason": "agent unavailable",
    }


def _fixed_reply(answer: str, status: str = "answered"):
    def node(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
        result = {
            "status": status,
            "answer": answer,
            "sources": [],
            "answer_found": True,
            "reason": None,
        }
        return {"result": result, "status": status}

    return node


def _clarification(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    answer = (state.get("result") or {}).get(
        "clarification_question"
    ) or "Could you share a bit more detail?"
    result = {
        "status": "answered",
        "answer": answer,
        "sources": [],
        "answer_found": False,
        "reason": None,
    }
    return {"result": result, "status": "answered"}


def _verified_owner(context: AnswerContext) -> TicketOwner | None:
    owner, claims = context.ticket_owner, context.claims
    if owner is None or claims is None:
        return None
    if (
        str(claims.get("sub")) == str(owner.user_id)
        and claims.get("tenant_id") == owner.tenant_id
        and claims.get("region") == owner.region
    ):
        return owner
    return None


def _owns_thread(owner: TicketOwner, thread: str) -> bool:
    prefix = f"{owner.tenant_id}:{owner.user_id}:"
    if not thread.startswith(prefix):
        return False
    try:
        return str(UUID(thread[len(prefix) :])) == thread[len(prefix) :]
    except ValueError:
        return False


def _tool_context(state, context, config):
    return ToolContext(
        context.connection,
        state["tenant_id"],
        state["persona"],
        context.resolve_config(state["tenant_id"]),
        _verified_owner(context),
        context.ticket_store,
        config.get("configurable", {}).get("thread_id"),
        context.known_issue_lookup,
        context.continue_after_known_issue,
        approval_clock=context.approval_clock,
        raise_unavailable=context.raise_unavailable,
    )


def _sign_in_required() -> AnswerState:
    result = {
        **_agentic_error(),
        "answer": "Please sign in to open or check support tickets.",
        "reason": "sign in required",
    }
    return {"result": result, "status": "withheld"}


def _policy_result(original: str, message: str) -> AnswerState | None:
    # A router rewrite can omit the requested action or resolve a follow-up.
    category = policy_decline(original)
    if category is None and original != message:
        category = policy_decline(message)
    if category is None:
        return None
    reply = REPLIES[category]
    result = {
        "status": "declined",
        "reason": f"policy:{category}",
        "topic_id": None,
        "reply": reply,
        "answer": reply,
        "sources": [],
    }
    return {"result": result, "status": "declined", "pending_approval": None}


def _ticket_status(
    state: AnswerState, runtime: Runtime[AnswerContext], config: RunnableConfig
) -> AnswerState:
    _start_step("ticket_status")
    if not _verified_owner(runtime.context):
        return _sign_in_required()
    original = mask_pii(runtime.context.raw_query).text
    if decline := _policy_result(original, mask_pii(state["query"]).text):
        return decline
    filters = runtime.context.ticket_status_filters
    observed = run_tool(
        "query_my_tickets" if filters else "get_my_tickets",
        filters or {},
        _tool_context(state, runtime.context, config),
    )
    if not observed.ok:
        return _fixed_reply(observed.error or "Tickets unavailable.", "withheld")(state, runtime)
    result = {
        "status": "answered",
        "answer": "Here are your recent tickets.",
        "tickets": (observed.data or {}).get("items", []),
        "sources": [],
        "answer_found": True,
    }
    return {"result": result, "status": "answered"}


def _fresh_ticket_conversation(previous):
    return {
        "shown_issues": previous.get("shown_issues", []),
        "draft": None,
        "last_question": None,
        "history": [],
        "answers": {},
        "question_counts": {},
    }


def _discard_ticket_draft(previous, context, owner):
    draft = previous.get("draft") or {}
    # Single and hybrid use the public draft ID. Agent tools return draft_id.
    draft_id = draft.get("id") or draft.get("draft_id")
    if draft_id:
        tickets.discard_submitted_draft(context.ticket_store, owner, UUID(str(draft_id)))


def _cancel_ticket(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    owner = _verified_owner(runtime.context)
    if not owner:
        return _sign_in_required()
    previous = state.get("ticket_conversation", {})
    _discard_ticket_draft(previous, runtime.context, owner)
    return {
        "status": "cancelled",
        "result": {
            "status": "cancelled",
            "answer": "Okay, I stopped this ticket. Nothing was sent.",
            "sources": [],
        },
        "ticket_conversation": _fresh_ticket_conversation(previous),
        "pending_approval": None,
    }


def _asks_about_field(message: str, field: str) -> bool:
    label = re.escape(field.replace("_", " "))
    normalized = _normalized_query(message).replace("’", "'").rstrip("?.! ")
    return bool(
        re.fullmatch(
            rf"(?:what do you mean(?: by)?|what is|what's|which) (?:(?:my|a|the) )?(?:{label}|that)",
            normalized,
        )
    )


def _field_help(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    conversation = state["ticket_conversation"]
    topic, field = conversation["last_question"]
    label = field.replace("_", " ")
    hint = None
    if topic:
        rules = tickets.get_topic(topic, state["tenant_id"])["fields"]
        hint = next((rule.get("hint") for rule in rules if rule["name"] == field), None)
    explanation = hint or f"It's the {label} for this ticket."
    question = conversation.get("question_text", state["result"]["answer"])
    answer = f"{explanation}\n\n{question}"
    return {
        "result": {**state["result"], "answer": answer, "reply": answer},
        "ticket_conversation": {**conversation, "question_text": question},
    }


def _resume_ticket(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    conversation = state["ticket_conversation"].copy()
    topic, field = conversation.pop("paused_question")
    answer = conversation.pop("paused_reply")
    status = "known_issue" if field == "known_issue" else "needs_info"
    conversation["last_question"] = (topic, field) if status == "needs_info" else None
    result = {"status": status, "answer": answer, "sources": []}
    if status == "needs_info":
        result.update(topic_id=topic, asked_field=field)
    return {"status": status, "result": result, "ticket_conversation": conversation}


def _run_ticket_node(state, runtime, config, handler):
    context = runtime.context
    owner = _verified_owner(context)
    if not owner:
        return _sign_in_required()
    previous = state.get("ticket_conversation", {})
    if previous.get("paused_question"):
        _discard_ticket_draft(previous, context, owner)
        previous = _fresh_ticket_conversation(previous)
    # Agent tool summaries omit the stored draft ID.
    draft = previous.get("draft")
    if draft and "id" in draft:
        try:
            tickets.load_draft(context.ticket_store, owner, UUID(str(draft["id"])))
        except HTTPException as error:
            if error.status_code != 404:
                raise
            if previous.get("last_question"):
                previous = {**previous, "draft": None}
            else:
                previous = _fresh_ticket_conversation(previous)
    shown = list(previous.get("shown_issues", []))
    answers = {topic: fields.copy() for topic, fields in previous.get("answers", {}).items()}
    counts = {topic: fields.copy() for topic, fields in previous.get("question_counts", {}).items()}
    history = previous.get("history", [])
    raw_query = context.raw_query or state.get("turn_query") or state["query"]
    # The gate stores this marker when the original input failed the secret check.
    if not context.raw_query and raw_query == "[SECRET]":
        reply = "Please remove passwords, card numbers or keys and try again."
        return _fixed_reply(reply, "declined")(state, runtime)
    try:
        masked, code_removed = ticket_assist.masked_issue_with_notice(raw_query)
    except HTTPException:
        masked = None
        code_removed = False
    # Preserve raw input for secret rejection and the code removal notice.
    message = raw_query
    if masked is not None and not code_removed:
        if context.raw_query:
            message = state["query"]
        else:
            # The router may have resolved a follow-up using earlier turns.
            try:
                standalone, removed = ticket_assist.masked_issue_with_notice(state["query"])
            except HTTPException:
                pass
            else:
                if not removed:
                    message = standalone
    try:
        history_message = ticket_assist.masked_issue(message)
    except HTTPException:
        history_message = None
    original = masked or mask_pii(raw_query).text
    if decline := _policy_result(original, history_message or mask_pii(message).text):
        return decline
    last_question = previous.get("last_question")
    if last_question and last_question[0] is None:
        history = []
    elif masked is not None and last_question:
        topic, field = last_question
        answers.setdefault(topic, {})[field] = masked
    tool_context = replace(
        _tool_context(state, context, config),
        shown_issues=tuple(shown),
        field_answers=answers,
        question_counts=counts,
        current_draft=previous.get("draft"),
    )
    result = handler(
        context.llm,
        "\n".join([*history, message]),
        tool_context,
        state.get("research_summary"),
    )
    if result.get("status") == "withheld":
        result.update(reply=WITHHELD_REPLY, answer=WITHHELD_REPLY)
        if not result.get("reason"):
            result["reason"] = "ticket unavailable"
    last_question = None
    if result.get("asked_field") == "problem" and not result.get("topic_id"):
        last_question = (None, "problem")
    elif result.get("asked_field") and result.get("topic_id"):
        topic, field = result["topic_id"], result["asked_field"]
        last_question = (topic, field)
        topic_counts = counts.setdefault(topic, {})
        topic_counts[field] = topic_counts.get(field, 0) + 1
    for source in result.get("sources", []):
        if source.get("id") not in shown:
            shown.append(source["id"])
    output: AnswerState = {
        "result": result,
        "status": result["status"],
        "pending_approval": result.get("pending_approval"),
        "ticket_conversation": {
            "history": [*history, history_message] if history_message else history,
            "shown_issues": shown,
            "answers": answers,
            "question_counts": counts,
            "last_question": last_question,
            "draft": result.get("draft") or previous.get("draft"),
        },
    }
    return output


def _ticket(
    state: AnswerState, runtime: Runtime[AnswerContext], config: RunnableConfig
) -> AnswerState:
    _start_step("ticket")
    settings = runtime.context.resolve_config(state["tenant_id"])
    handler = {"agent": run_ticket_agent, "single": run_single_ticket, "hybrid": run_hybrid_ticket}[
        settings.ticket_mode
    ]
    return _run_ticket_node(state, runtime, config, handler)


def _offer_ticket(
    state: AnswerState, runtime: Runtime[AnswerContext], config: RunnableConfig
) -> AnswerState:
    owner = _verified_owner(runtime.context)
    thread = config.get("configurable", {}).get("thread_id", "")
    if owner is None or not _owns_thread(owner, thread):
        return {"ticket_offer_accepted": False}
    return {
        "ticket_offer_accepted": interrupt({"offer": state["result"]["answer"]}) is True,
        "speculation": {"speculative": "skipped", "wasted_answer_tokens": 0},
    }


def _approval_reply(action, decision):
    if decision["status"] in {"approved", "already_approved"}:
        return {
            "submit_ticket": "Your ticket was submitted.",
            "add_comment": "Your comment was added.",
            "close_my_ticket": "Your ticket was closed.",
        }[action]
    if action == "submit_ticket":
        reason = decision.get("reason")
        if reason == "owner declined":
            return "Okay, I didn't submit the ticket."
        if reason in {"approval expired", "draft unavailable"}:
            return "That ticket review expired, so nothing was sent. Ask again to start a new one."
        if reason == "write failed":
            return "The ticket couldn't be submitted, so nothing was sent. Ask again to start a new one."
    return "The ticket action was not completed."


def _approve_ticket(
    state: AnswerState, runtime: Runtime[AnswerContext], config: RunnableConfig
) -> AnswerState:
    _start_step("approval")
    context = runtime.context
    owner = _verified_owner(context)
    thread = config.get("configurable", {}).get("thread_id", "")
    pending = state["pending_approval"]
    action = pending["action"]
    owned = (
        owner is not None
        and _owns_thread(owner, thread)
        and pending["thread_id"] == thread
        and pending["owner_id"] == str(owner.user_id)
        and pending["tenant_id"] == owner.tenant_id
    )
    if not owned:
        decision = {"status": "rejected", "reason": "owner or tenant mismatch"}
    else:
        enabled = context.resolve_config(owner.tenant_id).enabled_tools
        if "ticket_catalog" not in enabled or (
            action == "submit_ticket" and "submit_ticket" not in enabled
        ):
            decision = {"status": "rejected", "reason": "tool unavailable"}
        else:
            result = approval.approval_node(
                state,
                Runtime(
                    context=approval.ApprovalContext(
                        context.connection,
                        context.ticket_store,
                        owner,
                        owner.tenant_id,
                        thread,
                        clock=context.approval_clock,
                    )
                ),
            )
            decision = result["approval_result"]
        if action == "submit_ticket":
            tickets.discard_submitted_draft(
                context.ticket_store, owner, UUID(str(pending["target_id"]))
            )
    outcome = decision["status"]
    return {
        "approval_result": decision,
        "status": outcome,
        "result": {"status": outcome, "answer": _approval_reply(action, decision), "sources": []},
        "ticket_conversation": _fresh_ticket_conversation(state.get("ticket_conversation", {})),
        "pending_approval": None,
        "speculation": {"speculative": "skipped", "wasted_answer_tokens": 0},
    }


def _intent_target(state: AnswerState) -> str:
    if state.get("intent") == "withheld":
        return "agent_error"
    intent = state.get("intent")
    if intent in {"how_to", "troubleshoot"}:
        return "research"
    return (
        intent
        if intent
        in {
            "out_of_scope",
            "ticket_status",
            "create_ticket",
            "feature_request",
            "needs_clarification",
        }
        else "out_of_scope"
    )


def build_agentic_graph(*, checkpointer=None, ticket_intent=None, ticket_handler=None):
    graph = StateGraph(AnswerState, context_schema=AnswerContext)
    graph.add_node("gate", tracing.node("gate", _agentic_gate))
    graph.add_node("remember_turn", tracing.node("remember_turn", _remember_turn))
    graph.add_node("router", tracing.node("router", agentic_router))
    graph.add_node("research", tracing.node("research", agentic_research))
    graph.add_node(
        "out_of_scope",
        tracing.node(
            "out_of_scope",
            lambda state, runtime: (
                state.get("result")
                if state.get("intent") == "withheld"
                else _fixed_reply("I can only help with questions about this product.", "withheld")(
                    state, runtime
                )
            ),
        ),
    )
    graph.add_node("ticket_status", tracing.node("ticket_status", _ticket_status))
    graph.add_node("cancel_ticket", tracing.node("cancel_ticket", _cancel_ticket))
    graph.add_node("resume_ticket", tracing.node("resume_ticket", _resume_ticket))
    if ticket_handler is None:
        graph.add_node("ticket", tracing.node("ticket", _ticket))
    else:

        def ticket_node(
            state: AnswerState, runtime: Runtime[AnswerContext], config: RunnableConfig
        ):
            return _run_ticket_node(state, runtime, config, ticket_handler)

        graph.add_node("ticket", tracing.node("ticket", ticket_node))
    graph.add_node("field_help", tracing.node("field_help", _field_help))
    graph.add_node("offer_ticket", tracing.node("offer_ticket", _offer_ticket))
    graph.add_node("approval", tracing.node("approval", _approve_ticket))
    graph.add_node("needs_clarification", tracing.node("needs_clarification", _clarification))
    graph.add_node(
        "agent_error",
        tracing.node(
            "agent_error", lambda state, runtime: {"result": _agentic_error(), "status": "withheld"}
        ),
    )
    graph.add_edge(START, "gate")
    if ticket_intent not in {None, "create_ticket", "feature_request", "ticket_status"}:
        raise ValueError(f"Invalid direct ticket intent: {ticket_intent}")

    def after_gate(state: AnswerState, runtime: Runtime[AnswerContext]):
        conversation = state.get("ticket_conversation", {})
        question = conversation.get("last_question")
        continuing = question or state.get("status") == "known_issue"
        message = state["query"].strip()
        if (
            continuing or conversation.get("draft") or conversation.get("paused_question")
        ) and CANCEL_TICKET.fullmatch(message):
            return "cancel_ticket"
        if conversation.get("paused_question") and RESUME_TICKET.fullmatch(message):
            return "resume_ticket"
        if ticket_intent == "ticket_status":
            return "ticket_status"
        if question and _asks_about_field(message, question[1]):
            return "field_help"
        if ticket_intent:
            return "ticket"
        if question and is_field_reply(question, message, state["tenant_id"]):
            return "ticket"
        if (
            state.get("status") == "known_issue"
            and message.casefold().rstrip(".!") == "open a ticket anyway"
        ):
            return "ticket"
        if (
            not continuing
            and _verified_owner(runtime.context)
            and TICKET_REQUEST_PREFIX.match(message)
            and runtime.context.resolve_config(state["tenant_id"]).ticket_mode
            in {"single", "hybrid"}
        ):
            return "ticket"
        return "router"

    graph.add_conditional_edges(
        "gate",
        after_gate,
        {
            "ticket": "ticket",
            "ticket_status": "ticket_status",
            "cancel_ticket": "cancel_ticket",
            "resume_ticket": "resume_ticket",
            "router": "router",
            "field_help": "field_help",
        },
    )
    graph.add_conditional_edges(
        "router",
        _intent_target,
        {
            "research": "research",
            "out_of_scope": "out_of_scope",
            "ticket_status": "ticket_status",
            "create_ticket": "ticket",
            "feature_request": "ticket",
            "needs_clarification": "needs_clarification",
            "agent_error": "agent_error",
        },
    )
    graph.add_conditional_edges(
        "research",
        lambda state: (
            "offer"
            if state["status"] == "abstained" and not state.get("ticket_pause_notice")
            else "end"
        ),
        {"offer": "offer_ticket", "end": "remember_turn"},
    )
    graph.add_conditional_edges(
        "offer_ticket",
        lambda state: "ticket" if state["ticket_offer_accepted"] else "end",
        {"ticket": "ticket", "end": "remember_turn"},
    )
    graph.add_conditional_edges(
        "ticket",
        lambda state: "approval" if state["status"] == "pending_approval" else "end",
        {"approval": "approval", "end": "remember_turn"},
    )
    for name in (
        "approval",
        "cancel_ticket",
        "resume_ticket",
        "field_help",
        "out_of_scope",
        "ticket_status",
        "needs_clarification",
        "agent_error",
    ):
        graph.add_edge(name, "remember_turn")
    graph.add_edge("remember_turn", END)
    return graph.compile(checkpointer=checkpointer)


def research_fallback(llm, query: str, tool_context: ToolContext) -> dict[str, Any]:
    result = {**run_research(llm, query, tool_context), "fallback": True}
    if result["status"] == "withheld" or (
        result["status"] == "answered" and not (result.get("answer") or "").strip()
    ):
        result.update(status="withheld", answer=_agentic_error()["answer"], answer_found=False)
    if result["status"] == "answered":
        result["answer_path"] = "research"
    return result


def _cascade_research(state: AnswerState, runtime: Runtime[AnswerContext]) -> AnswerState:
    _start_step("fallback")
    context = runtime.context
    config = context.resolve_config(state["tenant_id"])
    tool_context = ToolContext(
        context.connection,
        state["tenant_id"],
        state["persona"],
        config,
        raise_unavailable=context.raise_unavailable,
    )
    result = research_fallback(context.llm, state["query"], tool_context)
    return {"result": result, "status": result["status"]}


def build_cascade_graph(*, checkpointer=None):
    graph = StateGraph(AnswerState, context_schema=AnswerContext)
    graph.add_node("gate", tracing.node("gate", gate))
    graph.add_node("retrieve", tracing.node("retrieve", retrieve))
    graph.add_node("respond", tracing.node("respond", respond))
    graph.add_node("research", tracing.node("research", _cascade_research))
    graph.add_edge(START, "gate")
    graph.add_edge("gate", "retrieve")
    graph.add_edge("retrieve", "respond")
    graph.add_conditional_edges(
        "respond",
        lambda state: (
            "end"
            if state.get("answer_flow") == "direct" or state["result"]["status"] == "answered"
            else "research"
        ),
        {"end": END, "research": "research"},
    )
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


class ThreadBusyError(RuntimeError):
    """Another turn is already running on this conversation."""

    code = "busy"


class ThreadConflictError(ValueError):
    """The requested turn conflicts with the current interaction."""

    def __init__(self, detail: str, *, code: Literal["pending", "no_pending"]):
        super().__init__(detail)
        self.code = code


class InvalidDecisionError(ValueError):
    """The response does not match the active interrupt."""


def _try_lock(connection, thread_id):
    return connection.execute(
        "SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS acquired", (thread_id,)
    ).fetchone()["acquired"]


def _unlock(connection, thread_id):
    connection.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (thread_id,))


@contextmanager
def _thread_lock(connection, thread_id):
    if not _try_lock(connection, thread_id):
        raise ThreadBusyError("A reply is still in progress for this conversation.")
    try:
        yield
    finally:
        _unlock(connection, thread_id)


def _existing_thread(snapshot, owner):
    values = snapshot.values
    if values.get("tenant_id") != owner.tenant_id or values.get("persona") != owner.region:
        raise PermissionError("owner or tenant mismatch")
    return snapshot


def read_thread(connection_string, owner, thread_id):
    if not _owns_thread(owner, thread_id):
        raise PermissionError("owner or tenant mismatch")
    config = {"configurable": {"thread_id": thread_id}}
    with postgres_checkpointer(connection_string) as saver:
        graph = build_agentic_graph(checkpointer=saver)
        in_progress = not _try_lock(saver.conn, thread_id)
        if not in_progress:
            _unlock(saver.conn, thread_id)
        return _existing_thread(graph.get_state(config), owner), in_progress


@contextmanager
def _locked_turn(
    connection_string, context, *, thread_id=None, resume=None, require_existing=False
):
    owner = _verified_owner(context)
    if owner is None:
        raise PermissionError("sign in required")
    if (thread_id is not None and not _owns_thread(owner, thread_id)) or (
        resume is not None and thread_id is None
    ):
        raise PermissionError("owner or tenant mismatch")
    if thread_id is None:
        thread_id = approval.new_thread_id(owner.tenant_id, owner.user_id)
    config = {"configurable": {"thread_id": thread_id}}
    with postgres_checkpointer(connection_string) as saver, _thread_lock(saver.conn, thread_id):
        graph = build_agentic_graph(checkpointer=saver)
        snapshot = graph.get_state(config)
        if require_existing:
            _existing_thread(snapshot, owner)
        interrupted = bool(snapshot.interrupts)
        if resume is not None and not interrupted:
            raise ThreadConflictError(
                "This conversation has no pending interaction.", code="no_pending"
            )
        if resume is None and interrupted:
            raise ThreadConflictError(
                "Resolve the pending interaction before starting a new turn.", code="pending"
            )
        if require_existing and resume is not None:
            offer = "offer" in snapshot.interrupts[0].value
            if offer != isinstance(resume, bool):
                raise InvalidDecisionError("Decision does not match the pending interaction.")
        yield graph, config, Command(resume=resume) if resume is not None else {}, thread_id


def run_agentic_turn(connection_string, context, **options):
    """Invoke or resume a private ticket thread using the PostgreSQL saver."""
    with _locked_turn(connection_string, context, **options) as (graph, config, inputs, thread_id):
        state = graph.invoke(inputs, config, context=context)
        return {"thread_id": thread_id, **state}


_STEP_NAMES = {
    "gate": "gate",
    "router": "router",
    "research": "answer",
    "fallback": "research",
    "ticket": "ticket",
    "ticket_status": "ticket",
    "approval": "approval",
}
_PUBLIC_TOOLS = frozenset(_TOOLS) | frozenset(_TICKET_TOOLS)


def stream_chat_graph(graph, context, inputs, config=None, *, thread_id=None):
    """Project graph events into public metadata, keeping values private until completion."""
    state = {}
    interrupts = ()
    active = set()
    chunks = graph.stream(
        inputs, config, context=context, stream_mode=["updates", "custom", "values"]
    )
    with closing(chunks):
        for mode, data in chunks:
            if mode == "values":
                state = data
            elif mode == "custom" and isinstance(data, dict):
                node = data.get("node")
                if isinstance(node, str) and node in _STEP_NAMES:
                    active.add(node)
                    yield {"type": "step", "name": _STEP_NAMES[node], "state": "start"}
                elif (
                    data.get("type") == "tool"
                    and isinstance(data.get("name"), str)
                    and data["name"] in _PUBLIC_TOOLS
                    and isinstance(data.get("ok"), bool)
                ):
                    yield {"type": "tool", "name": data["name"], "ok": data["ok"]}
            elif mode == "updates":
                if "__interrupt__" in data:
                    interrupts = data["__interrupt__"]
                    if "approval" in active:
                        active.remove("approval")
                        yield {"type": "step", "name": "approval", "state": "end"}
                for node, update in data.items():
                    if node == "research" and "fallback" in active:
                        active.remove("fallback")
                        yield {"type": "step", "name": "research", "state": "end"}
                    if node not in active:
                        continue
                    active.remove(node)
                    event = {"type": "step", "name": _STEP_NAMES[node], "state": "end"}
                    if node == "router":
                        event["intent"] = update["intent"]
                    if node == "research":
                        event["path"] = "research" if update["result"].get("fallback") else "direct"
                    yield event
    # Internal only. The API applies its normal reply projection before sending anything.
    yield {
        "type": "result",
        "state": {**state, "thread_id": thread_id, "__interrupt__": interrupts},
    }


def stream_agentic_turn(connection_string, context, **options):
    with _locked_turn(connection_string, context, **options) as (graph, config, inputs, thread_id):
        yield from stream_chat_graph(graph, context, inputs, config, thread_id=thread_id)
