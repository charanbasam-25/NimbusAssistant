"""Access-scoped research tools for the Nimbus agent workflow."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException
from langgraph.config import get_stream_writer
from pydantic import BaseModel, ConfigDict, Field

from nimbus_api import tickets, tracing
from nimbus_api.access import PERSONA_ACCESS, Persona
from nimbus_api.config import TenantConfig
from nimbus_api.dense import search_known_issues
from nimbus_api.hybrid import rank_answer_candidates
from nimbus_api.pii import mask_pii

logger = logging.getLogger(__name__)
UNSURE_FIELD_REPLIES = {
    "i'm not sure",
    "not sure",
    "i don't know",
    "don't know",
    "i do not know",
    "unsure",
    "idk",
    "dunno",
    "no idea",
}


def utc_now():
    return datetime.now(UTC)


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SearchKbArgs(ToolArgs):
    query: str = Field(min_length=1, max_length=300)
    article_type: Literal["article", "feature_request", "known_issue"] | None = None
    limit: int = Field(default=5, ge=1, le=10)


class ReadArticleArgs(ToolArgs):
    article_id: UUID = Field(strict=False)


class CheckKnownIssuesArgs(ToolArgs):
    topic: str = Field(min_length=1, max_length=200)


class LookupCatalogArgs(ToolArgs):
    topic_id: str | None = Field(default=None, max_length=64)


class GetMyTicketsArgs(ToolArgs):
    status: Literal["draft", "submitted", "open", "closed"] | None = None
    limit: int = Field(default=10, ge=1, le=20)


class QueryMyTicketsArgs(ToolArgs):
    status: Literal["draft", "submitted", "open", "closed"] | None = None
    topic_id: str | None = Field(default=None, max_length=64)
    since_days: int | None = Field(default=None, ge=1, le=365)
    text: str | None = Field(default=None, max_length=100)
    limit: int = Field(default=10, ge=1, le=20)


class DraftTicketArgs(ToolArgs):
    topic_id: str = Field(min_length=1, max_length=64)
    fields: dict[str, str] = Field(default_factory=dict)


@dataclass(frozen=True)
class ToolContext:
    connection: Any
    tenant_id: str
    persona: Persona
    config: TenantConfig
    owner: tickets.TicketOwner | None = None
    store: Any | None = None
    thread_id: str | None = None
    known_issue_lookup: Any | None = None
    continue_after_known_issue: bool = False
    approval_clock: Callable[[], datetime] = utc_now
    shown_issues: tuple[str, ...] = ()
    field_answers: dict[str, dict[str, str]] = field(default_factory=dict)
    question_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    current_draft: dict[str, Any] | None = None
    raise_unavailable: bool = False


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    data: dict[str, Any] | None = None
    error: str | None = None
    evidence_ids: list[str] = field(default_factory=list)


def search_kb(args: SearchKbArgs, context: ToolContext) -> ToolResult:
    try:
        with context.connection.transaction():
            depth = 100 if args.article_type else context.config.retrieval.hybrid_candidate_depth
            hits = rank_answer_candidates(
                context.connection,
                args.query,
                context.persona,
                context.tenant_id,
                context.config.retrieval,
                depth,
            )
            ids = list(dict.fromkeys(hit["document_id"] for hit in hits))
            if not ids:
                return ToolResult(ok=True, data={"items": []})
            rows = context.connection.execute(
                "SELECT id::text, source_path, metadata->>'article_type' FROM documents "
                "WHERE tenant_id = %s AND id = ANY(%s::uuid[])",
                (context.tenant_id, ids),
            ).fetchall()
            paths = {str(row[0]): row[1] for row in rows}
            types = {str(row[0]): row[2] for row in rows}
            items = []
            seen = set()
            for hit in hits:
                document_id = str(hit["document_id"])
                article_type = types.get(document_id)
                if document_id in seen or (args.article_type and article_type != args.article_type):
                    continue
                seen.add(document_id)
                items.append(
                    {
                        "id": document_id,
                        "source_path": paths.get(document_id) or hit.get("source_path") or "",
                        "title": hit.get("title") or "",
                        "url": hit.get("source_url") or "",
                        "article_type": article_type,
                        "snippet": (hit.get("content") or "")[:300],
                        "score": float(hit.get("score") or 0),
                    }
                )
                if len(items) == args.limit:
                    break
            return ToolResult(
                ok=True, data={"items": items}, evidence_ids=[item["id"] for item in items]
            )
    except Exception as error:  # noqa: BLE001 — Return a safe tool error for unexpected backend failures.
        logger.warning("search_kb failed: %s", type(error).__name__)
        return ToolResult(ok=False, error="search unavailable")


def read_article(args: ReadArticleArgs, context: ToolContext) -> ToolResult:
    try:
        with context.connection.transaction():
            audiences, regions = PERSONA_ACCESS[context.persona]
            rows = context.connection.execute(
                """SELECT d.title, d.source_url, d.metadata->>'article_type', d.source_path, c.ordinal, c.content
                   FROM documents d JOIN chunks c
                     ON c.document_id = d.id AND c.tenant_id = d.tenant_id
                   WHERE d.id = %s AND d.tenant_id = %s
                     AND d.audience = ANY(%s::text[]) AND d.region = ANY(%s::text[])
                     AND NOT c.flagged
                   ORDER BY c.ordinal""",
                (args.article_id, context.tenant_id, audiences, regions),
            ).fetchall()
            if not rows:
                return ToolResult(ok=False, error="not found")
            title, url, article_type, source_path = rows[0][:4]
            remaining = 8000
            chunks = []
            for row in rows:
                if remaining <= 0:
                    break
                text = row[5][:remaining]
                chunks.append(text)
                remaining -= len(text)
            article_text = "\n".join(chunks)[:8000]
            return ToolResult(
                ok=True,
                data={
                    "id": str(args.article_id),
                    "source_path": source_path,
                    "title": title,
                    "url": url,
                    "article_type": article_type,
                    "text": article_text,
                },
                evidence_ids=[str(args.article_id)],
            )
    except Exception as error:  # noqa: BLE001 — Return a safe tool error for unexpected backend failures.
        logger.warning("read_article failed: %s", type(error).__name__)
        return ToolResult(ok=False, error="article unavailable")


def check_known_issues(args: CheckKnownIssuesArgs, context: ToolContext) -> ToolResult:
    try:
        with context.connection.transaction():
            threshold = context.config.retrieval.known_issue_min_similarity
            if threshold is None:
                return search_kb(
                    SearchKbArgs(query=args.topic, article_type="known_issue"), context
                )
            hits = search_known_issues(
                context.connection, args.topic, context.persona, context.tenant_id
            )
            items = [
                {
                    "id": hit["document_id"],
                    "source_path": hit["source_path"],
                    "title": hit["title"],
                    "url": hit["source_url"] or "",
                    "article_type": "known_issue",
                    "snippet": hit["content"][:300],
                    "score": hit["score"],
                }
                for hit in hits
                if hit["score"] >= threshold
            ]
            return ToolResult(
                ok=True, data={"items": items}, evidence_ids=[item["id"] for item in items]
            )
    except Exception as error:  # noqa: BLE001 — Return a safe tool error for unexpected backend failures.
        logger.warning("check_known_issues failed: %s", type(error).__name__)
        return ToolResult(ok=False, error="search unavailable")


def _tool_spec(name: str, description: str, model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    schema.pop("title", None)
    properties = schema.get("properties", {})
    original_required = set(schema.get("required", []))
    schema["required"] = list(properties)
    for field_name, field_schema in properties.items():
        if field_name not in original_required:
            if "type" in field_schema:
                types = field_schema["type"]
                types = types if isinstance(types, list) else [types]
                if "null" not in types:
                    field_schema["type"] = [*types, "null"]
            elif "anyOf" in field_schema and not any(
                "null" in option.get("type", []) for option in field_schema["anyOf"]
            ):
                field_schema["anyOf"].append({"type": "null"})
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": schema,
            "strict": True,
        },
    }


TOOL_SPECS = [
    _tool_spec("search_kb", "Search access-scoped support knowledge.", SearchKbArgs),
    _tool_spec("read_article", "Read an access-scoped support article.", ReadArticleArgs),
    _tool_spec("check_known_issues", "Find known issues for a topic.", CheckKnownIssuesArgs),
]

TICKET_TOOL_SPECS = [
    _tool_spec("lookup_catalog", "View ticket topics or a topic form.", LookupCatalogArgs),
    _tool_spec("get_my_tickets", "List your submitted tickets.", GetMyTicketsArgs),
    _tool_spec("query_my_tickets", "Search your tickets.", QueryMyTicketsArgs),
    _tool_spec("draft_ticket", "Create a private ticket draft for review.", DraftTicketArgs),
]


def _ticket_enabled(context: ToolContext, *, draft=False):
    if context.owner is None:
        return ToolResult(ok=False, error="sign in required")
    required = {"ticket_catalog"}
    if draft:
        required.add("draft_ticket")
    if context.config.ticket_catalog is None or not required.issubset(context.config.enabled_tools):
        return ToolResult(ok=False, error="tool unavailable")
    return None


def _ticket_item(row):
    if not hasattr(row, "get"):
        row = dict(zip(("id", "subject", "status", "topic_id", "created_at", "updated_at"), row))
    return {
        "id": str(row.get("id")),
        "subject": row.get("subject"),
        "status": row.get("status"),
        "topic": row.get("topic_id"),
        "created": row.get("created_at"),
        "updated": row.get("updated_at"),
    }


def tool_error(error, context, *, fallback="tool unavailable"):
    if isinstance(error, HTTPException) and isinstance(error.detail, str):
        if (
            error.status_code == 404
            and error.detail == "Unknown ticket topic"
            and _ticket_enabled(context) is None
        ):
            try:
                _, topics = tickets.catalog(context.tenant_id)
                return ToolResult(False, data={"valid_topic_ids": list(topics)}, error=error.detail)
            except Exception:  # noqa: BLE001, S110 — Catalog hints are optional on an error path.
                pass
        return ToolResult(False, error=mask_pii(error.detail).text[:300])
    logger.warning("Tool failed: %s", type(error).__name__)
    return ToolResult(False, error=fallback)


_OPTION_PATTERNS = {
    ("wix", "bookings", "issue", "calendar sync"): (
        r"calendar\s+(?:sync(?:ing)?|"
        r"(?:takes? (?:ages|too long|a long time) to|won['’]t|doesn['’]t|can['’]t|fails? to)\s+sync|"
        r"(?:isn['’]t|is not|not)\s+syncing)"
    )
}


def fill_catalog_options(topic, fields, message, tenant_id):
    """Use exact catalog spellings and recover unambiguous options named by the user."""
    fields = fields.copy()
    for rule in tickets.editable_fields(topic, tenant_id):
        if rule["type"] != "select":
            continue
        name, options = rule["name"], rule["options"]
        value = fields.get(name, "").strip().casefold()
        canonical = next((option for option in options if option.casefold() == value), None)
        if canonical and canonical.casefold() != "other":
            fields[name] = canonical
            continue
        matches = []
        for option in options:
            if option.casefold() == "other":
                continue
            key = (tenant_id, topic["id"], name, option)
            pattern = _OPTION_PATTERNS.get(key, re.escape(option))
            for match in re.finditer(rf"(?<!\w){pattern}(?!\w)", message, re.IGNORECASE):
                prefix = message[max(0, match.start() - 30) : match.start()]
                if not re.search(
                    r"\b(?:not|no|never|don't|without)\b[^.!?\n]*$", prefix, re.IGNORECASE
                ):
                    matches.append(option)
                    break
        if len(matches) == 1:
            fields[name] = matches[0]
        elif canonical:
            fields[name] = canonical
    return fields


def normalize_field_reply(reply):
    return reply.strip().rstrip(".!?").casefold().replace("’", "'")


def draft_question(topic, missing, *, counts=None, answers=None):
    counts = counts or {}
    answers = answers or {}
    rules = {rule["name"]: rule for rule in topic["fields"]}
    eligible = [
        name
        for name in missing
        if name in rules
        and name not in {"subject", "description"}
        and counts.get(name, 0) < 2
        and not (
            rules[name]["type"] == "select"
            and normalize_field_reply(answers.get(name, "")) in UNSURE_FIELD_REPLIES
        )
    ]
    question = tickets.next_question({"frozen": False, "follow_ups": 0}, eligible)
    if question:
        rule = rules[question["field"]]
        if rule["type"] == "select":
            question["text"] = f"Which fits best: {', '.join(rule['options'])}?"
    return question


def lookup_catalog(args: LookupCatalogArgs, context: ToolContext) -> ToolResult:
    unavailable = _ticket_enabled(context)
    if unavailable:
        return unavailable
    try:
        data, topics = tickets.catalog(context.tenant_id)
        if args.topic_id is None:
            return ToolResult(
                ok=True,
                data={
                    "catalog_version": data["catalog_version"],
                    "topics": [
                        {key: topic[key] for key in ("id", "label", "description")}
                        for topic in topics.values()
                    ],
                },
            )
        topic = tickets.get_topic(args.topic_id, context.tenant_id)
        return ToolResult(
            ok=True,
            data={
                "topic_id": args.topic_id,
                "label": topic["label"],
                "notice": topic.get("notice"),
                "fields": tickets.editable_fields(topic, context.tenant_id),
            },
        )
    except Exception as error:  # noqa: BLE001 — Return a safe tool error for unexpected backend failures.
        return tool_error(error, context, fallback="catalog unavailable")


def get_my_tickets(args: GetMyTicketsArgs, context: ToolContext) -> ToolResult:
    unavailable = _ticket_enabled(context)
    if unavailable:
        return unavailable
    try:
        rows = tickets.my_tickets(context.connection, context.owner)
        rows = [row for row in rows if args.status is None or row.get("status") == args.status]
        return ToolResult(
            ok=True, data={"items": [_ticket_item(row) for row in rows[: args.limit]]}
        )
    except Exception as error:  # noqa: BLE001 — Return a safe tool error for unexpected backend failures.
        logger.warning("get_my_tickets failed: %s", type(error).__name__)
        return ToolResult(ok=False, error="tickets unavailable")


def query_my_tickets(args: QueryMyTicketsArgs, context: ToolContext) -> ToolResult:
    unavailable = _ticket_enabled(context)
    if unavailable:
        return unavailable
    clauses = ["owner_user_id = %s", "tenant_id = %s"]
    params: list[Any] = [context.owner.user_id, context.tenant_id]
    if args.status is not None:
        clauses.append("status = %s")
        params.append(args.status)
    if args.topic_id is not None:
        clauses.append("topic_id = %s")
        params.append(args.topic_id)
    if args.since_days is not None:
        clauses.append("created_at >= now() - (%s * interval '1 day')")
        params.append(args.since_days)
    if args.text is not None:
        clauses.append("(subject ILIKE %s OR body ILIKE %s)")
        params.extend([f"%{args.text}%", f"%{args.text}%"])
    params.append(args.limit)
    sql = (
        "SELECT id::text, subject, status, topic_id, created_at, "
        "COALESCE(submitted_at, created_at) AS updated_at FROM tickets WHERE "
        + " AND ".join(clauses)
        + " ORDER BY created_at DESC, id DESC LIMIT %s"
    )
    try:
        with context.connection.transaction():
            context.connection.execute("SET TRANSACTION READ ONLY")
            rows = context.connection.execute(sql, tuple(params)).fetchall()
        return ToolResult(ok=True, data={"items": [_ticket_item(row) for row in rows]})
    except Exception as error:  # noqa: BLE001 — Return a safe tool error for unexpected backend failures.
        logger.warning("query_my_tickets failed: %s", type(error).__name__)
        return ToolResult(ok=False, error="tickets unavailable")


def draft_ticket(args: DraftTicketArgs, context: ToolContext) -> ToolResult:
    unavailable = _ticket_enabled(context, draft=True)
    if unavailable:
        return unavailable
    if context.store is None:
        return ToolResult(ok=False, error="draft unavailable")
    try:
        draft = tickets.create_draft(
            context.store,
            context.owner,
            tickets.DraftInput(topic_id=args.topic_id, fields=args.fields),
        )
        topic = tickets.get_topic(args.topic_id, context.tenant_id)
        _, missing = tickets.validated_fields(topic, draft["fields"], tenant_id=context.tenant_id)
        return ToolResult(
            ok=True,
            data={
                "draft_id": str(draft["id"]),
                "revision": draft["revision"],
                "missing_fields": missing,
                "next_question": draft_question(
                    topic,
                    missing,
                    counts=context.question_counts.get(topic["id"]),
                    answers=context.field_answers.get(topic["id"]),
                ),
            },
        )
    except Exception as error:  # noqa: BLE001 — Return a safe tool error for unexpected backend failures.
        return tool_error(error, context, fallback="draft unavailable")


_TOOLS = {
    "search_kb": (SearchKbArgs, search_kb),
    "read_article": (ReadArticleArgs, read_article),
    "check_known_issues": (CheckKnownIssuesArgs, check_known_issues),
}

_TICKET_TOOLS = {
    "lookup_catalog": (LookupCatalogArgs, lookup_catalog),
    "get_my_tickets": (GetMyTicketsArgs, get_my_tickets),
    "query_my_tickets": (QueryMyTicketsArgs, query_my_tickets),
    "draft_ticket": (DraftTicketArgs, draft_ticket),
}


def run_tool(name: str, raw_args: str | dict[str, Any], context: ToolContext) -> ToolResult:
    registry = _TOOLS | _TICKET_TOOLS
    with tracing.span(
        "run_tool", "TOOL", **{"tool.name": name if name in registry else "unknown"}
    ) as current:
        result = _run_tool(name, raw_args, context, registry)
        tracing.annotate(current, **{"tool.ok": result.ok})
        return result


def _run_tool(name, raw_args, context, registry):
    if name not in registry:
        return ToolResult(ok=False, error="unknown tool")
    result = _run_registered_tool(registry[name], raw_args, context)
    try:
        writer = get_stream_writer()
    except RuntimeError:
        # Tools also run outside LangGraph in the evaluation runners.
        return result
    writer({"type": "tool", "name": name, "ok": result.ok})
    return result


def _run_registered_tool(tool, raw_args, context):
    if isinstance(raw_args, str):
        import json

        try:
            raw_args = json.loads(raw_args)
        except (ValueError, TypeError) as error:
            logger.warning("run_tool argument JSON failed: %s", type(error).__name__)
            return ToolResult(ok=False, error="invalid JSON")
    if not isinstance(raw_args, dict):
        return ToolResult(ok=False, error="invalid arguments")
    model, function = tool
    try:
        args = model.model_validate(raw_args)
    except (ValueError, TypeError) as error:
        logger.warning("run_tool argument validation failed: %s", type(error).__name__)
        return ToolResult(ok=False, error="invalid arguments")
    try:
        return function(args, context)
    except Exception as error:  # noqa: BLE001 — Return a safe tool error for unexpected backend failures.
        return tool_error(error, context)
