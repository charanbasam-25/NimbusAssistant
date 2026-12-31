"""Bounded ticket conversation with server-controlled approval proposals."""

import inspect
import json
import re
import time
from dataclasses import asdict, replace
from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field

from nimbus_api import ticket_assist, tickets
from nimbus_api.agent import approval
from nimbus_api.agent.tools import (
    TICKET_TOOL_SPECS,
    UNSURE_FIELD_REPLIES,
    DraftTicketArgs,
    ToolArgs,
    ToolResult,
    _ticket_enabled,
    _tool_spec,
    draft_question,
    fill_catalog_options,
    normalize_field_reply,
    run_tool,
    tool_error,
)
from nimbus_api.llm import (
    ChatLLM,
    ChatServiceError,
    ToolCall,
    chat_with_tools_span,
    temporary_response_format,
    tool_result_message,
)
from nimbus_api.pii import mask_pii

MAX_STEPS = 8
MAX_TOKENS = 16_000
MAX_SECONDS = 45
WITHHELD_REPLY = (
    "I can't complete that right now. I can help with your own tickets or open a new one."
)
PROMPT = Path(__file__).resolve().parents[1] / "prompts/ticket.v1.md"
TICKET_REQUEST_PREFIX = re.compile(
    r"^(?:(?:(?:please|can you|could you|can i|i want to|i need to|i['’]d like to)\s+)?"
    r"(?:open|create|file|submit|raise|log)\s+(?:(?:a|an|new|support)\s+)*(?:ticket|support case)"
    r"|(?:i need|i want|i['’]d like|can i get|can i have)\s+a\s+(?:support\s+)?ticket)\b",
    re.IGNORECASE,
)
BARE_TICKET_REQUEST = re.compile(
    r"(?:(?:please|can (?:i|you)|could (?:i|you)|i (?:want|need) to)\s+)*"
    r"(?:open|create|file|submit|raise)\s+(?:(?:a|an|new|support)\s+)*"
    r"(?:ticket|support case)(?:\s+please)?[.!?]*",
    re.IGNORECASE,
)
CANCEL_TICKET = re.compile(
    r"(?:(?:ok|okay|actually|please)[,!.]?\s+)?"
    r"(?:cancel(?:\s+(?:it|the\s+ticket))?|stop|never\s*mind|forget\s+it|no\s+thanks|not\s+now"
    r"|i\s+don['’]t\s+need\s+a\s+ticket(?:\s+anymore)?|don['’]t\s+open\s+(?:a|the)\s+ticket)"
    r"[.!?,;:]*",
    re.IGNORECASE,
)
RESUME_TICKET = re.compile(
    r"(?:(?:ok|okay)[,!.]?\s+)?(?:continue my ticket|back to my ticket|resume the ticket|go back to the ticket)[.!?]*",
    re.IGNORECASE,
)
SUBMISSION_CONFIRMATION = re.compile(
    r"\b(?:confirm|approval|would you like|do you want|shall i|should i|can i)\b"
    r"[^.!?\n]{0,100}\b(?:submit|submission)\b"
    r"|\b(?:submit|submission)\b[^.!?\n]{0,100}\b(?:confirm|confirmation|approval)\b[^.!?\n]*\?",
    re.IGNORECASE,
)


class FinishArgs(ToolArgs):
    reply: str = Field(min_length=1, max_length=2000)
    status: Literal["needs_info", "pending_approval", "known_issue", "duplicate", "declined"]


SPECS = [
    *TICKET_TOOL_SPECS,
    *approval.APPROVAL_TOOL_SPECS,
    _tool_spec("finish", "Finish with one question or a brief reply.", FinishArgs),
]
TICKET_NAMES = {spec["function"]["name"] for spec in TICKET_TOOL_SPECS}


@lru_cache(maxsize=1)
def _prompt():
    return PROMPT.read_text(encoding="utf-8")


def _result(status, reply="", **details):
    answer = WITHHELD_REPLY if status == "withheld" else mask_pii(reply).text
    if status == "withheld" and not details.get("reason"):
        details["reason"] = "ticket unavailable"
    return {"status": status, "reply": answer, "answer": answer, "sources": [], **details}


def _code_notice(result, removed):
    if removed and result["status"] != "withheld":
        reply = f"{ticket_assist.CODE_NOTICE} {result['reply']}".strip()
        result.update(reply=reply, answer=reply)
    return result


def _observation(call, result):
    payload = json.dumps(asdict(result), ensure_ascii=False, default=str)
    payload = payload.replace("<", "&lt;").replace(">", "&gt;")
    return tool_result_message(call, f"<retrieved>{payload[:6000]}</retrieved>")


def _fixed_topic(message, context):
    route = ticket_assist.route_override(message, ticket_agent=True)
    configured = context.config.ticket_rule_topics
    if route == ticket_assist.RouteOverride.SECURITY:
        return configured.security if configured else "security_concern"
    if route == ticket_assist.RouteOverride.PAYMENT_DISPUTE:
        if configured:
            return configured.payment_dispute
        return (
            "payments_payouts"
            if "payments_payouts" in tickets.catalog(context.tenant_id)[1]
            else "billing_refund"
        )
    if route == ticket_assist.RouteOverride.BILLING:
        if configured:
            return configured.billing
        _, topics = tickets.catalog(context.tenant_id)
        return "plans_billing" if "plans_billing" in topics else "billing_refund"
    return None


def is_field_reply(question, message, tenant_id):
    if normalize_field_reply(message) in UNSURE_FIELD_REPLIES:
        return True
    topic, field = question
    if topic is not None:
        entry = tickets.get_topic(topic, tenant_id)
        rule = next((rule for rule in entry["fields"] if rule["name"] == field), None)
        if rule and rule["type"] == "select":
            return any(
                re.search(rf"(?<!\w){re.escape(option)}(?!\w)", message, re.IGNORECASE)
                for option in rule["options"]
            )
    return "?" not in message and len(message.split()) <= 6


def conversation_fields(topic, proposed, message, context):
    fields = fill_catalog_options(topic, proposed, message, context.tenant_id)
    if not fields.get("subject", "").strip():
        fields["subject"] = message.strip().partition("\n")[0][:120] or "Support request"
    if not fields.get("description", "").strip():
        fields["description"] = message.strip()[:2000] or fields["subject"]
    answers = context.field_answers.get(topic["id"], {})
    for rule in topic["fields"]:
        name = rule["name"]
        if name not in answers:
            continue
        answer = normalize_field_reply(answers[name])
        if rule["type"] != "select":
            if answer not in UNSURE_FIELD_REPLIES:
                fields[name] = re.sub(r"^(?:It's|It is) (.+)\.$", r"\1", answers[name])
        elif answer in UNSURE_FIELD_REPLIES:
            fields.pop(name, None)
            if rule["required"] and "other" in rule.get("options", []):
                fields[name] = "other"
        else:
            choice = answer.removeprefix("it's ").removeprefix("it is ")
            for option in rule["options"]:
                if option.casefold() == choice:
                    fields[name] = option
                    break
    return fields


def _pending(result, topic=None):
    return _result(
        "pending_approval",
        "Review the proposed action in the approval card.",
        pending_approval=result.data["approval"],
        topic_id=topic,
    )


def propose_complete_draft(draft_id, revision, context, approval_context):
    if "submit_ticket" not in context.config.enabled_tools:
        return ToolResult(False, error="tool unavailable")
    return approval.request_approval(
        approval.ApprovalArgs(action="submit_ticket", draft_id=draft_id, revision=revision),
        approval_context,
    )


def _duplicates(topic, message, context, approval_context):
    result = run_tool(
        "query_my_tickets",
        {
            "topic_id": topic,
            "status": "open",
            "since_days": 14,
            "limit": 1,
        },
        context,
    )
    if not result.ok:
        return _result("withheld", reason=result.error)
    items = (result.data or {}).get("items", [])
    if not items:
        return None
    proposal = approval.request_approval(
        approval.ApprovalArgs(
            action="add_comment", ticket_id=UUID(items[0]["id"]), comment=message[:2000]
        ),
        approval_context,
    )
    if proposal.ok:
        return _pending(proposal, topic)
    return _result("duplicate", "You already have an open ticket for this topic.", topic_id=topic)


def _request_approval(raw, context, approval_context, fixed_topic, message):
    args = approval.ApprovalArgs.model_validate(raw)
    if args.action == "submit_ticket":
        if "submit_ticket" not in context.config.enabled_tools:
            return ToolResult(False, error="tool unavailable"), None
        if args.draft_id is None:
            return ToolResult(False, error="draft required"), None
        _, draft = tickets.load_draft(context.store, context.owner, args.draft_id)
        topic = draft["topic_id"]
        if fixed_topic and topic != fixed_topic:
            return ToolResult(False, error="draft must use the fixed topic"), None
        _, missing = tickets.validated_fields(
            tickets.get_topic(topic, context.tenant_id),
            draft["fields"],
            tenant_id=context.tenant_id,
        )
        if missing:
            return ToolResult(False, error="draft is incomplete"), None
        duplicate = _duplicates(topic, message, context, approval_context)
        if duplicate:
            return ToolResult(True, data=duplicate), duplicate
    result = approval.request_approval(args, approval_context)
    topic = topic if args.action == "submit_ticket" else fixed_topic
    return result, _pending(result, topic) if result.ok else None


def _known_issues(message, context):
    args = {"topic": message[:200]}
    try:
        known = (
            context.known_issue_lookup(args["topic"], context)
            if context.known_issue_lookup
            else run_tool("check_known_issues", args, context)
        )
    except Exception as error:  # noqa: BLE001 — Convert tool failures into safe ticket observations.
        known = tool_error(error, context)
    if context.raise_unavailable and known.error == "search unavailable":
        raise ChatServiceError("Retrieval unavailable")
    if known.ok:
        items = [
            item
            for item in (known.data or {}).get("items", [])
            if item.get("id") not in context.shown_issues
        ]
        known = ToolResult(True, data={"items": items})
    sources = (
        [
            {key: item.get(key) for key in ("id", "title", "url", "source_path")}
            for item in (known.data or {}).get("items", [])
        ]
        if known.ok
        else []
    )
    return args, known, sources


def _known_notice(result, sources):
    if sources and result["status"] != "withheld":
        titles = [str(source["title"]) for source in sources if source["title"]]
        notice = (
            f"Related known issues: {', '.join(titles)}."
            if titles
            else "I found related known issues."
        )
        reply = mask_pii(f"{notice} {result['reply']}".strip()).text
        result.update(reply=reply, answer=reply, sources=sources)
    return result


def run_hybrid_ticket(llm, message, context, research_summary=None):
    """Apply deterministic ticket checks, then use one v1 draft proposal."""
    return _run_single_call_ticket(llm, message, context, hybrid=True)


def run_single_ticket(llm, message, context, research_summary=None):
    return _run_single_call_ticket(llm, message, context, hybrid=False)


def _run_single_call_ticket(llm, message, context, *, hybrid):
    unavailable = _ticket_enabled(context)
    if unavailable:
        return _result("withheld", reason=unavailable.error)
    if context.owner.tenant_id != context.tenant_id:
        return _result("withheld", reason="owner or tenant mismatch")
    try:
        issue, code_removed = ticket_assist.masked_issue_with_notice(message)
    except HTTPException:
        return _result("declined", "Please remove passwords, card numbers or keys and try again.")
    if context.current_draft is None and BARE_TICKET_REQUEST.fullmatch(issue.strip()):
        return _code_notice(
            _result(
                "needs_info",
                "Sure. What's going wrong? Tell me what you were trying to do and what happened.",
                asked_field="problem",
            ),
            code_removed,
        )
    fixed = _fixed_topic(issue, context)
    sources = _known_issues(issue, context)[2] if hybrid else []
    if (
        sources
        and fixed is None
        and not (context.shown_issues or context.continue_after_known_issue)
    ):
        return _code_notice(
            _result(
                "known_issue",
                "I found a known issue that may help. You can still open a ticket.",
                sources=sources,
                topic_id=None,
            ),
            code_removed,
        )
    approval_context = approval.ApprovalContext(
        context.connection,
        context.store,
        context.owner,
        context.tenant_id,
        context.thread_id or approval.new_thread_id(context.tenant_id, context.owner.user_id),
        context.approval_clock,
    )
    if hybrid and fixed and context.current_draft is None:
        duplicate = _duplicates(fixed, issue, context, approval_context)
        if duplicate:
            return _code_notice(_known_notice(duplicate, sources), code_removed)
    try:
        draft = context.current_draft
        if draft is None:
            schema = ticket_assist.draft_response_format(tenant_id=context.tenant_id)
            with temporary_response_format(llm, schema):
                proposal = ticket_assist.propose_draft(
                    llm,
                    issue,
                    context.tenant_id,
                    raise_unavailable=context.raise_unavailable,
                )
            if proposal is None:
                return _code_notice(
                    _known_notice(_result("declined", "I couldn't prepare a ticket."), sources),
                    code_removed,
                )
            if fixed and fixed != proposal.topic_id:
                proposal = tickets.DraftInput(
                    topic_id=fixed,
                    fields={
                        name: value
                        for name, value in proposal.fields.items()
                        if name in {"subject", "description"}
                    },
                )
            if not (hybrid and fixed):
                duplicate = _duplicates(proposal.topic_id, issue, context, approval_context)
                if duplicate:
                    return _code_notice(_known_notice(duplicate, sources), code_removed)
            entry = tickets.get_topic(proposal.topic_id, context.tenant_id)
            proposal.fields = conversation_fields(entry, proposal.fields, issue, context)
            draft = tickets.create_draft(context.store, context.owner, proposal)
        else:
            entry = tickets.get_topic(draft["topic_id"], context.tenant_id)
            fields = conversation_fields(entry, draft["fields"], issue, context)
            draft = tickets.edit_draft(
                context.store,
                context.owner,
                UUID(str(draft["id"])),
                tickets.DraftEdit(revision=UUID(str(draft["revision"])), fields=fields),
            )
    except HTTPException:
        return _code_notice(
            _result("declined", "I couldn't prepare a ticket from those details."), code_removed
        )
    entry = tickets.get_topic(draft["topic_id"], context.tenant_id)
    question = draft_question(
        entry,
        draft["missing_fields"],
        counts=context.question_counts.get(entry["id"]),
        answers=context.field_answers.get(entry["id"]),
    )
    if question:
        result = _result(
            "needs_info",
            question["text"],
            topic_id=draft["topic_id"],
            asked_field=question["field"],
            draft=draft,
        )
    elif draft["missing_fields"]:
        result = _result(
            "declined", "I can continue when you have the remaining ticket details.", draft=draft
        )
    else:
        proposal = propose_complete_draft(draft["id"], draft["revision"], context, approval_context)
        result = (
            _pending(proposal, draft["topic_id"])
            if proposal.ok
            else _result("withheld", reason=proposal.error)
        )
        result["draft"] = draft
    result["fixed_topic"] = fixed
    return _code_notice(_known_notice(result, sources), code_removed)


def run_ticket_agent(llm, message, context, research_summary=None):
    started = time.monotonic()
    unavailable = _ticket_enabled(context)
    if unavailable:
        return _result("withheld", unavailable.error, reason=unavailable.error)
    if context.owner.tenant_id != context.tenant_id:
        return _result("withheld", reason="owner or tenant mismatch")
    try:
        message, code_removed = ticket_assist.masked_issue_with_notice(message)
    except HTTPException:
        return _result("declined", "Please remove passwords, card numbers or keys and try again.")

    fixed = _fixed_topic(message, context)
    known_args, known, sources = _known_issues(message, context)
    if (
        sources
        and fixed is None
        and not (context.shown_issues or context.continue_after_known_issue)
    ):
        return _code_notice(
            _result(
                "known_issue",
                "I found a known issue that may help. You can still open a ticket.",
                sources=sources,
                topic_id=None,
            ),
            code_removed,
        )

    result = _run_ticket_loop(
        llm, message, context, research_summary, fixed, known_args, known, started
    )
    result["fixed_topic"] = fixed
    result = _known_notice(result, sources)
    return _code_notice(result, code_removed)


def _run_ticket_loop(llm, message, context, research_summary, fixed, known_args, known, started):
    thread_id = context.thread_id or approval.new_thread_id(
        context.tenant_id, context.owner.user_id
    )
    approval_context = approval.ApprovalContext(
        context.connection,
        context.store,
        context.owner,
        context.tenant_id,
        thread_id,
        context.approval_clock,
    )
    if fixed:
        try:
            duplicate = _duplicates(fixed, message, context, approval_context)
        except Exception as error:  # noqa: BLE001 — Convert tool failures into safe ticket observations.
            observed = tool_error(error, context)
            duplicate = _result("withheld", reason=observed.error)
        if duplicate:
            return duplicate
    instructions = _prompt()
    if fixed:
        instructions += f"\nThe rules selected topic {fixed}. Use that topic for the draft."
    known_call = ToolCall("initial-known-issues", "check_known_issues", known_args)
    messages = [
        {"role": "system", "content": instructions},
        {"role": "user", "content": message},
        {"role": "assistant", "content": None, "tool_calls": [known_call.as_api_call()]},
        _observation(known_call, known),
    ]
    if research_summary:
        handoff = ToolCall("research-handoff", "research_summary", {})
        messages.extend(
            [
                {"role": "assistant", "content": None, "tool_calls": [handoff.as_api_call()]},
                _observation(handoff, ToolResult(True, data=research_summary)),
            ]
        )

    token_total = 0
    for _ in range(MAX_STEPS):
        remaining = MAX_SECONDS - (time.monotonic() - started)
        if remaining <= 0:
            return _result("withheld", reason="45 second wall time budget exceeded")
        client = (
            replace(llm, timeout=min(llm.timeout, 15, remaining)) if type(llm) is ChatLLM else llm
        )
        method = client.chat_with_tools
        parameters = inspect.signature(method).parameters
        estimate = (len(json.dumps(messages, default=str)) + len(json.dumps(SPECS))) // 4
        max_tokens = min(400, MAX_TOKENS - token_total - estimate)
        if max_tokens <= 0:
            return _result("withheld", reason="16,000 token budget exceeded")
        kwargs = {"max_tokens": max_tokens, "tool_choice": "required"}
        if "temperature" in parameters:
            kwargs["temperature"] = 0
        if "timeout" in parameters:
            kwargs["timeout"] = min(15, remaining)
        try:
            turn = chat_with_tools_span(client, messages.copy(), SPECS, "llm.ticket", **kwargs)
        except (ChatServiceError, TimeoutError, OSError):
            return _result("withheld", reason="model unavailable")
        usage = (getattr(client, "usage", None) or {}).get("total_tokens")
        token_total += usage if isinstance(usage, int) else estimate + max_tokens
        messages.append(turn.assistant_message())
        terminal = None
        for index, call in enumerate(turn.tool_calls):
            result = ToolResult(False, error="ignored")
            if (
                index == 0
                and token_total <= MAX_TOKENS
                and time.monotonic() - started < MAX_SECONDS
            ):
                try:
                    result, terminal = _handle_call(call, context, approval_context, fixed, message)
                except (ValueError, TypeError):
                    result = ToolResult(False, error="invalid arguments")
                except Exception as error:  # noqa: BLE001 — Convert tool failures into safe ticket observations.
                    result = tool_error(error, context)
            messages.append(_observation(call, result))
        if time.monotonic() - started >= MAX_SECONDS:
            return _result("withheld", reason="45 second wall time budget exceeded")
        if token_total > MAX_TOKENS:
            return _result("withheld", reason="16,000 token budget exceeded")
        if terminal is not None:
            return terminal
    return _result("withheld", reason="8 step limit reached")


def _handle_call(call, context, approval_context, fixed, message):
    if call.name == "finish":
        args = FinishArgs.model_validate(call.arguments)
        if SUBMISSION_CONFIRMATION.search(args.reply):
            return ToolResult(False, error="Complete the draft to open the approval card."), None
        if args.status == "needs_info" or "?" in args.reply:
            return ToolResult(
                False,
                error="Use draft_ticket with the chosen topic; the server asks for missing fields.",
            ), None
        if args.status != "declined":
            return ToolResult(False, error="status requires a verified tool result"), None
        return ToolResult(True), _result(args.status, args.reply, topic_id=fixed)
    if call.name == "request_approval":
        return _request_approval(call.arguments, context, approval_context, fixed, message)
    if call.name not in TICKET_NAMES:
        return ToolResult(False, error="unknown tool"), None
    raw = call.arguments
    if call.name == "draft_ticket":
        args = DraftTicketArgs.model_validate(raw)
        topic = fixed or args.topic_id
        unavailable = _ticket_enabled(context, draft=True)
        if unavailable:
            return unavailable, None
        entry = tickets.get_topic(topic, context.tenant_id)
        if not fixed:
            duplicate = _duplicates(topic, message, context, approval_context)
            if duplicate:
                return ToolResult(True, data=duplicate), duplicate
        fields = conversation_fields(entry, args.fields, message, context)
        result = run_tool(call.name, {"topic_id": topic, "fields": fields}, context)
        question = (result.data or {}).get("next_question")
        if result.ok and question:
            return result, _result(
                "needs_info",
                question["text"],
                topic_id=topic,
                asked_field=question["field"],
                draft=result.data,
            )
        if result.ok and not result.data["missing_fields"]:
            proposal = propose_complete_draft(
                result.data["draft_id"],
                result.data["revision"],
                context,
                approval_context,
            )
            if proposal.ok:
                return result, _pending(proposal, topic)
            return ToolResult(False, data=result.data, error=proposal.error), None
        if result.ok:
            return result, _result(
                "declined",
                "I can continue when you have the remaining ticket details.",
                topic_id=topic,
            )
        return result, None
    return run_tool(call.name, raw, context), None
