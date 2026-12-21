"""Approval request boundary tests."""
from uuid import uuid4

import pytest

from nimbus_api.agent import approval, tools
from nimbus_api.tickets import TicketOwner


def test_request_approval_is_read_only_and_write_functions_are_not_model_tools():
    class Store:
        def get(self, key):
            import json
            return json.dumps({"revision": str(revision), "topic_id": "other", "fields": {"subject": "S"}, "frozen": False})

    class Connection:
        def transaction(self):
            from contextlib import nullcontext
            return nullcontext()
        def cursor(self, **kwargs):
            raise AssertionError("ticket draft approval must not query or write Postgres")

    revision = uuid4()
    owner = TicketOwner(uuid4(), "R1", "owner@example.test", "wix")
    ctx = approval.ApprovalContext(Connection(), Store(), owner, "wix", approval.new_thread_id("wix", owner.user_id))
    result = approval.request_approval(
        approval.ApprovalArgs(action="submit_ticket", draft_id=uuid4(), revision=revision), ctx
    )
    assert result.ok and result.data["approval"]["revision"] == revision
    spec_names = {spec["function"]["name"] for spec in (*tools.TOOL_SPECS, *tools.TICKET_TOOL_SPECS, *approval.APPROVAL_TOOL_SPECS)}
    assert spec_names == {"search_kb", "read_article", "check_known_issues", "lookup_catalog", "get_my_tickets", "query_my_tickets", "draft_ticket", "request_approval"}
    assert "_perform_write" not in spec_names


def _seed_user(db, tenant="wix"):
    user_id = uuid4()
    db.execute(
        "INSERT INTO users (id, email, password_hash, home_region, tenant_id) VALUES (%s, %s, 'fixture', 'R1', %s)",
        (user_id, f"{user_id}@example.test", tenant),
    )
    return TicketOwner(user_id, "R1", f"{user_id}@example.test", tenant)


def _ctx(db, store, owner, thread=None):
    from nimbus_api.agent.approval import ApprovalContext
    return ApprovalContext(db, store, owner, owner.tenant_id, thread or approval.new_thread_id(owner.tenant_id, owner.user_id))


@pytest.mark.integration
def test_submit_approval_writes_once_and_rejects_stale_expired_and_wrong_owner():
    import psycopg
    from nimbus_api.config import database_url
    from nimbus_api.rate_limit import get_rate_store
    from nimbus_api import tickets

    store = get_rate_store()
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        owner = _seed_user(db)
        other = _seed_user(db)
        draft = tickets.create_draft(store, owner, tickets.DraftInput(
            topic_id="other", fields={"subject": "Approved", "description": "Approval fixture"}))
        store.delete(tickets.draft_key(owner, draft["id"]))
        store.set(tickets.draft_key(owner, draft["id"]), __import__("json").dumps({
            "topic_id": "other", "revision": str(draft["revision"]),
            "fields": {"subject": "Approved", "description": "Approval fixture"}, "frozen": False}), ex=1800)
        context = _ctx(db, store, owner)
        request = approval.request_approval(approval.ApprovalArgs(action="submit_ticket", draft_id=draft["id"], revision=__import__("uuid").UUID(draft["revision"])), context)
        pending = request.data["approval"]
        assert db.execute("SELECT count(*) FROM tickets WHERE id = %s", (draft["id"],)).fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM ticket_approval_results").fetchone()[0] == 0

        assert approval.resume_approval(pending, {"approved": False, "revision": draft["revision"]}, context)["status"] == "rejected"
        other_context = _ctx(db, store, other, thread=context.thread_id)
        assert approval.resume_approval(pending, {"approved": True, "revision": draft["revision"]}, other_context)["status"] == "rejected"
        stale = {**pending, "revision": str(uuid4())}
        assert approval.resume_approval(stale, {"approved": True, "revision": uuid4()}, context)["status"] == "rejected"
        expired = {**pending, "expires_at": "2000-01-01T00:00:00+00:00"}
        assert approval.resume_approval(expired, {"approved": True, "revision": draft["revision"]}, context)["reason"] == "approval expired"

        result = approval.resume_approval(pending, {"approved": True, "revision": draft["revision"]}, context)
        repeated = approval.resume_approval(pending, {"approved": True, "revision": draft["revision"]}, context)
        assert result["status"] == "approved" and repeated["status"] == "already_approved"
        assert db.execute("SELECT count(*) FROM tickets WHERE id = %s AND status = 'submitted'", (draft["id"],)).fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM ticket_approval_results").fetchone()[0] == 1


@pytest.mark.integration
def test_comment_and_close_approvals_recheck_ownership_and_state():
    import psycopg
    from nimbus_api.config import database_url
    from nimbus_api.rate_limit import get_rate_store

    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        owner, other = _seed_user(db), _seed_user(db)
        ticket_id = uuid4()
        other_ticket_id = uuid4()
        for ticket, user, tenant in ((ticket_id, owner, "wix"), (other_ticket_id, other, "wix")):
            db.execute("INSERT INTO tickets (id, owner_user_id, region, subject, category, body, status, tenant_id) "
                       "VALUES (%s, %s, 'R1', 'Approval fixture', 'other', 'Body', 'open', %s)", (ticket, user.user_id, tenant))
        store = get_rate_store()
        context = _ctx(db, store, owner)
        foreign = approval.request_approval(approval.ApprovalArgs(action="close_my_ticket", ticket_id=other_ticket_id), context)
        assert foreign.ok is False
        comment = approval.request_approval(approval.ApprovalArgs(action="add_comment", ticket_id=ticket_id, comment="Please review this."), context)
        pending = comment.data["approval"]
        assert db.execute("SELECT count(*) FROM events WHERE event_type = 'ticket_comment'").fetchone()[0] == 0
        done = approval.resume_approval(pending, {"approved": True, "revision": None}, context)
        assert done["status"] == "approved"
        assert db.execute("SELECT attributes->>'comment' FROM events WHERE event_type = 'ticket_comment'").fetchone()[0] == "Please review this."
        close = approval.request_approval(approval.ApprovalArgs(action="close_my_ticket", ticket_id=ticket_id), context).data["approval"]
        assert approval.resume_approval(close, {"approved": True, "revision": None}, context)["result"]["status"] == "closed"
        assert db.execute("SELECT status FROM tickets WHERE id = %s", (ticket_id,)).fetchone()[0] == "closed"
        assert approval.resume_approval(close, {"approved": True, "revision": None}, context)["status"] == "already_approved"
