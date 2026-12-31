"""Owner-confirmed ticket writes, isolated from research tools."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any, Literal
from uuid import UUID, uuid4

from langgraph.types import interrupt
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from nimbus_api import tickets
from nimbus_api.agent.tools import ToolResult, _tool_spec, utc_now
from nimbus_api.tickets import TicketOwner

logger = logging.getLogger(__name__)
EXPIRY = timedelta(minutes=30)


class ApprovalArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["submit_ticket", "add_comment", "close_my_ticket"]
    draft_id: UUID | None = None
    revision: UUID | None = None
    ticket_id: UUID | None = None
    comment: str | None = Field(default=None, max_length=2000)


class ResumeApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: bool
    revision: UUID | None = None


@dataclass(frozen=True)
class ApprovalContext:
    connection: Any
    store: Any
    owner: TicketOwner | None
    tenant_id: str
    thread_id: str
    clock: Callable[[], datetime] = utc_now


def new_thread_id(tenant_id: str, user_id: UUID) -> str:
    return f"{tenant_id}:{user_id}:{uuid4()}"


def _key(thread_id: str, pending: dict[str, Any]) -> str:
    parts = [
        thread_id,
        pending["action"],
        str(pending["target_id"]),
        str(pending["revision"] or "-"),
    ]
    if pending["action"] == "add_comment":
        parts.append(sha256(pending["comment"].encode("utf-8")).hexdigest())
    raw = "\x1f".join(parts)
    return sha256(raw.encode("utf-8")).hexdigest()


def _owned_ticket(connection, owner: TicketOwner, ticket_id: UUID, *, lock=False):
    locking_clause = " FOR SHARE" if lock else ""
    with connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            "SELECT id, subject, status, tenant_id FROM tickets "
            "WHERE id = %s AND owner_user_id = %s AND tenant_id = %s" + locking_clause,
            (ticket_id, owner.user_id, owner.tenant_id),
        ).fetchone()


def request_approval(args: ApprovalArgs, context: ApprovalContext) -> ToolResult:
    """Prepare a human-readable approval. This function never writes."""
    if context.owner is None:
        return ToolResult(ok=False, error="sign in required")
    if context.tenant_id != context.owner.tenant_id:
        return ToolResult(ok=False, error="owner or tenant mismatch")
    try:
        now = context.clock()
        if args.action == "submit_ticket":
            if (
                args.draft_id is None
                or args.revision is None
                or args.ticket_id is not None
                or args.comment is not None
            ):
                return ToolResult(ok=False, error="invalid approval request")
            _, draft = tickets.load_draft(context.store, context.owner, args.draft_id)
            if draft["revision"] != str(args.revision):
                return ToolResult(ok=False, error="stale revision")
            topic = tickets.get_topic(draft["topic_id"], context.tenant_id)
            summary = {
                "action": args.action,
                "topic": topic["label"],
                "fields": draft["fields"],
                "revision": str(args.revision),
                "target_id": str(args.draft_id),
            }
        else:
            if args.ticket_id is None or args.draft_id is not None or args.revision is not None:
                return ToolResult(ok=False, error="invalid approval request")
            if args.action == "add_comment" and (args.comment is None or not args.comment.strip()):
                return ToolResult(ok=False, error="comment required")
            if args.action == "close_my_ticket" and args.comment is not None:
                return ToolResult(ok=False, error="invalid approval request")
            with context.connection.transaction():
                row = _owned_ticket(context.connection, context.owner, args.ticket_id)
            if row is None:
                return ToolResult(ok=False, error="ticket not found")
            if args.action == "close_my_ticket" and row["status"] != "open":
                return ToolResult(ok=False, error="ticket is not open")
            summary = {
                "action": args.action,
                "ticket": {"id": str(args.ticket_id), "subject": row["subject"]},
                "comment": args.comment if args.action == "add_comment" else None,
                "revision": None,
                "target_id": str(args.ticket_id),
            }
        pending = {
            **summary,
            "owner_id": str(context.owner.user_id),
            "tenant_id": context.tenant_id,
            "thread_id": context.thread_id,
            "created_at": now.isoformat(),
            "expires_at": (now + EXPIRY).isoformat(),
        }
        return ToolResult(ok=True, data={"status": "pending_approval", "approval": pending})
    except Exception as error:  # noqa: BLE001 — Fail closed on approval and storage errors.
        logger.warning("request_approval failed: %s", type(error).__name__)
        return ToolResult(ok=False, error="approval unavailable")


APPROVAL_TOOL_SPECS = [
    _tool_spec(
        "request_approval",
        "Request owner approval for a ticket action; does not write.",
        ApprovalArgs,
    )
]


def _perform_write(context: ApprovalContext, pending: dict[str, Any]):
    action = pending["action"]
    target_id = UUID(str(pending["target_id"]))
    revision = UUID(str(pending["revision"])) if pending.get("revision") else None
    key = _key(context.thread_id, pending)
    with context.connection.transaction():
        inserted = context.connection.execute(
            "INSERT INTO ticket_approval_results "
            "(idempotency_key, thread_id, action, target_id, tenant_id, owner_user_id, result) "
            "VALUES (%s, %s, %s, %s, %s, %s, '{}'::jsonb) "
            "ON CONFLICT (idempotency_key) DO NOTHING RETURNING idempotency_key",
            (key, context.thread_id, action, target_id, context.tenant_id, context.owner.user_id),
        ).fetchone()
        if inserted is None:
            return _existing_result(context, pending) or {
                "status": "rejected",
                "reason": "result unavailable",
            }

        if action == "submit_ticket":
            if revision is None:
                raise ValueError("missing revision")
            tickets.confirm_draft(
                context.connection, context.store, context.owner, target_id, revision
            )
            value = {"ticket_id": str(target_id), "status": "submitted"}
        else:
            if action == "add_comment":
                if _owned_ticket(context.connection, context.owner, target_id, lock=True) is None:
                    raise PermissionError("ticket not found")
                text = pending.get("comment")
                context.connection.execute(
                    "INSERT INTO events (request_id, event_type, severity, attributes, tenant_id) "
                    "VALUES (%s, 'ticket_comment', 'info', %s, %s)",
                    (
                        uuid4(),
                        Jsonb(
                            {
                                "ticket_id": str(target_id),
                                "owner_user_id": str(context.owner.user_id),
                                "comment": text,
                            }
                        ),
                        context.tenant_id,
                    ),
                )
                value = {"ticket_id": str(target_id), "comment_added": True}
            elif action == "close_my_ticket":
                changed = context.connection.execute(
                    "UPDATE tickets SET status = 'closed' WHERE id = %s AND owner_user_id = %s "
                    "AND tenant_id = %s AND status = 'open' RETURNING id",
                    (target_id, context.owner.user_id, context.tenant_id),
                ).fetchone()
                if changed is None:
                    raise PermissionError("ticket is not open")
                value = {"ticket_id": str(target_id), "status": "closed"}
            else:
                raise ValueError("unsupported action")
        context.connection.execute(
            "UPDATE ticket_approval_results SET result = %s WHERE idempotency_key = %s",
            (Jsonb(value), key),
        )
        return {"status": "approved", "result": value}


def _existing_result(context: ApprovalContext, pending: dict[str, Any]):
    key = _key(context.thread_id, pending)
    with context.connection.transaction():
        row = context.connection.execute(
            "SELECT result FROM ticket_approval_results "
            "WHERE idempotency_key = %s AND tenant_id = %s AND owner_user_id = %s",
            (key, context.tenant_id, context.owner.user_id),
        ).fetchone()
    return {"status": "already_approved", "result": row[0]} if row else None


def resume_approval(
    pending: dict[str, Any], payload: dict[str, Any], context: ApprovalContext
) -> dict[str, Any]:
    if context.owner is None:
        return {"status": "rejected", "reason": "sign in required"}
    try:
        resume = ResumeApproval.model_validate(payload)
    except (ValueError, TypeError):
        return {"status": "rejected", "reason": "invalid approval response"}
    if (
        pending.get("owner_id") != str(context.owner.user_id)
        or pending.get("tenant_id") != context.tenant_id
        or pending.get("tenant_id") != context.owner.tenant_id
        or pending.get("thread_id") != context.thread_id
        or not context.thread_id.startswith(f"{context.tenant_id}:{context.owner.user_id}:")
    ):
        return {"status": "rejected", "reason": "owner or tenant mismatch"}
    try:
        if context.clock() >= datetime.fromisoformat(pending["expires_at"]):
            return {"status": "rejected", "reason": "approval expired"}
    except (KeyError, TypeError, ValueError):
        return {"status": "rejected", "reason": "approval expired"}
    if not resume.approved:
        return {"status": "rejected", "reason": "owner declined"}
    action = pending.get("action")
    expected = UUID(str(pending["revision"])) if pending.get("revision") else None
    if resume.revision != expected:
        return {"status": "rejected", "reason": "stale revision"}
    previous = _existing_result(context, pending)
    if previous is not None:
        return previous
    if action == "add_comment":
        with context.connection.transaction():
            if (
                _owned_ticket(context.connection, context.owner, UUID(str(pending["target_id"])))
                is None
            ):
                return {"status": "rejected", "reason": "ticket not found"}
    elif action == "close_my_ticket":
        with context.connection.transaction():
            row = _owned_ticket(context.connection, context.owner, UUID(str(pending["target_id"])))
            if row is None or row["status"] != "open":
                return {"status": "rejected", "reason": "ticket is not open"}
    elif action == "submit_ticket":
        try:
            _, draft = tickets.load_draft(
                context.store, context.owner, UUID(str(pending["target_id"]))
            )
        except Exception:  # noqa: BLE001 — Fail closed on approval and storage errors.
            return {"status": "rejected", "reason": "draft unavailable"}
        if draft["revision"] != str(resume.revision):
            return {"status": "rejected", "reason": "stale revision"}
    else:
        return {"status": "rejected", "reason": "invalid approval request"}
    try:
        return _perform_write(context, pending)
    except tickets.TicketRoutingError as error:
        return {"status": "rejected", "reason": error.detail}
    except Exception as error:  # noqa: BLE001 — Fail closed on approval and storage errors.
        logger.warning("approved ticket write failed: %s", type(error).__name__)
        return {"status": "rejected", "reason": "write failed"}


def approval_node(state, runtime):
    """LangGraph node: interrupt with the exact summary, then revalidate and write."""
    context: ApprovalContext = runtime.context
    pending = state["pending_approval"]
    summary = {
        key: pending[key]
        for key in ("action", "topic", "fields", "revision", "ticket", "comment")
        if key in pending
    }
    payload = interrupt(summary)
    result = resume_approval(pending, payload, context)
    return {"approval_result": result}
