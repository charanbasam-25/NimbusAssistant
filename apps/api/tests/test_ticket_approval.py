"""Approval boundary and PostgreSQL/Redis integration tests."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from runpy import run_path
from threading import Barrier
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from nimbus_api import tickets
from nimbus_api.agent import approval, tools
from nimbus_api.config import database_url
from nimbus_api.rate_limit import get_rate_store
from nimbus_api.tickets import TicketOwner
from sqlalchemy import create_engine


def test_request_approval_is_read_only_and_json_safe():
    revision = uuid4()
    draft_id = uuid4()

    class Store:
        def get(self, key):
            return json.dumps({"revision": str(revision), "topic_id": "other", "fields": {}})

    owner = TicketOwner(uuid4(), "R1", "owner@example.test", "wix")
    ctx = _ctx(None, Store(), owner)
    pending = _request(ctx, "submit_ticket", draft_id=draft_id, revision=revision)
    assert json.loads(json.dumps(pending)) == pending
    assert pending["revision"] == str(revision)
    assert pending["target_id"] == str(draft_id)
    names = {
        spec["function"]["name"]
        for spec in (*tools.TOOL_SPECS, *tools.TICKET_TOOL_SPECS, *approval.APPROVAL_TOOL_SPECS)
    }
    assert names == {
        "search_kb",
        "read_article",
        "check_known_issues",
        "lookup_catalog",
        "get_my_tickets",
        "query_my_tickets",
        "draft_ticket",
        "request_approval",
    }


def test_resume_rejects_guest_wrong_prefix_and_invalid_expiry():
    owner = TicketOwner(uuid4(), "R1", "owner@example.test", "wix")
    ctx = _ctx(None, None, owner)
    pending = {"tenant_id": "wix", "owner_id": str(owner.user_id), "thread_id": ctx.thread_id}
    assert _resume(replace(ctx, owner=None), pending)["reason"] == "sign in required"
    wrong = replace(ctx, thread_id=approval.new_thread_id("wix", uuid4()))
    assert (
        _resume(wrong, {**pending, "thread_id": wrong.thread_id})["reason"]
        == "owner or tenant mismatch"
    )
    for expiry in (None, 123, "2020-01-01", "2000-01-01T00:00:00+00:00"):
        assert _resume(ctx, {**pending, "expires_at": expiry})["reason"] == "approval expired"


def _seed_user(db, tenant="wix"):
    user_id = uuid4()
    email = f"{user_id}@example.test"
    db.execute(
        "INSERT INTO users (id, email, password_hash, home_region, tenant_id) "
        "VALUES (%s, %s, 'fixture', 'R1', %s)",
        (user_id, email, tenant),
    )
    return TicketOwner(user_id, "R1", email, tenant)


def _ctx(db, store, owner):
    thread = approval.new_thread_id(owner.tenant_id, owner.user_id)
    return approval.ApprovalContext(db, store, owner, owner.tenant_id, thread)


def _request(ctx, action, **kwargs):
    result = approval.request_approval(approval.ApprovalArgs(action=action, **kwargs), ctx)
    assert result.ok, result.error
    return result.data["approval"]


def _resume(ctx, pending, *, approved=True, **overrides):
    payload = {"approved": approved, "revision": pending.get("revision"), **overrides}
    return approval.resume_approval(pending, payload, ctx)


def _results(ctx):
    return ctx.connection.execute(
        "SELECT count(*) FROM ticket_approval_results "
        "WHERE tenant_id = %s AND owner_user_id = %s AND thread_id = %s",
        (ctx.tenant_id, ctx.owner.user_id, ctx.thread_id),
    ).fetchone()[0]


def _ticket_status(ctx, target):
    row = ctx.connection.execute(
        "SELECT status FROM tickets WHERE tenant_id = %s AND owner_user_id = %s AND id = %s",
        (ctx.tenant_id, ctx.owner.user_id, target),
    ).fetchone()
    return row[0] if row else None


def _draft(ctx):
    fields = {"subject": "Approved", "description": "Approval fixture"}
    return tickets.create_draft(
        ctx.store, ctx.owner, tickets.DraftInput(topic_id="other", fields=fields)
    )


@pytest.mark.integration
def test_submit_rejects_wrong_owner_tenant_revision_and_real_draft_edit():
    store = get_rate_store()
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        ctx = _ctx(db, store, _seed_user(db))
        peer = _seed_user(db)
        draft = _draft(ctx)
        target = draft["id"]
        try:
            pending = _request(ctx, "submit_ticket", draft_id=target, revision=draft["revision"])
            assert _resume(ctx, pending, approved=False)["reason"] == "owner declined"
            assert _resume(ctx, pending, revision=str(uuid4()))["reason"] == "stale revision"
            assert (
                _resume(replace(ctx, owner=peer), pending)["reason"] == "owner or tenant mismatch"
            )
            other_tenant = replace(
                ctx, tenant_id="nimbus-cloud", owner=replace(ctx.owner, tenant_id="nimbus-cloud")
            )
            assert _resume(other_tenant, pending)["reason"] == "owner or tenant mismatch"
            edited = tickets.edit_draft(
                store,
                ctx.owner,
                target,
                tickets.DraftEdit(
                    revision=UUID(draft["revision"]),
                    fields={"subject": "Changed", "description": "Approval fixture"},
                ),
            )
            assert edited["revision"] != draft["revision"]
            assert _resume(ctx, pending)["reason"] == "stale revision"
            assert _ticket_status(ctx, target) is None
            assert _results(ctx) == _results(other_tenant) == 0
        finally:
            store.delete(tickets.draft_key(ctx.owner, target))


def _seed_ticket(ctx):
    target = uuid4()
    ctx.connection.execute(
        "INSERT INTO tickets (id, owner_user_id, region, subject, category, body, status, tenant_id) "
        "VALUES (%s, %s, 'R1', 'Approval fixture', 'other', 'Body', 'open', %s)",
        (target, ctx.owner.user_id, ctx.tenant_id),
    )
    return target


def _comments(ctx, target):
    return ctx.connection.execute(
        "SELECT attributes->>'comment' FROM events WHERE event_type = 'ticket_comment' "
        "AND tenant_id = %s AND attributes->>'owner_user_id' = %s "
        "AND attributes->>'ticket_id' = %s ORDER BY id",
        (ctx.tenant_id, str(ctx.owner.user_id), str(target)),
    ).fetchall()


@pytest.mark.integration
def test_comments_deduplicate_exact_text_and_recheck_owner():
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        ctx = _ctx(db, None, _seed_user(db))
        peer = _ctx(db, None, _seed_user(db))
        target = _seed_ticket(ctx)
        args = approval.ApprovalArgs(action="add_comment", ticket_id=target, comment="Review")
        assert approval.request_approval(args, peer).error == "ticket not found"
        first = _request(ctx, "add_comment", ticket_id=target, comment="Review")
        second = _request(ctx, "add_comment", ticket_id=target, comment="Review ")
        stale = _request(ctx, "add_comment", ticket_id=target, comment="Never written")
        assert _comments(ctx, target) == []
        assert _resume(ctx, first)["status"] == "approved"
        assert _resume(ctx, first)["status"] == "already_approved"
        assert _resume(ctx, second)["status"] == "approved"
        db.execute(
            "UPDATE tickets SET owner_user_id = %s WHERE id = %s", (peer.owner.user_id, target)
        )
        assert _resume(ctx, stale)["reason"] == "ticket not found"
        assert _comments(ctx, target) == [("Review",), ("Review ",)]
        assert (
            db.execute(
                "SELECT attributes->>'owner_user_id' FROM events WHERE tenant_id = %s "
                "AND event_type = 'ticket_comment' AND attributes->>'ticket_id' = %s ORDER BY id",
                (ctx.tenant_id, str(target)),
            ).fetchall()
            == [(str(ctx.owner.user_id),)] * 2
        )
        assert _results(ctx) == 2


@pytest.mark.integration
def test_close_rechecks_open_status_and_ownership():
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        ctx = _ctx(db, None, _seed_user(db))
        peer = _ctx(db, None, _seed_user(db))
        closed, reassigned, normal = (_seed_ticket(ctx) for _ in range(3))
        pending = [
            _request(ctx, "close_my_ticket", ticket_id=target)
            for target in (closed, reassigned, normal)
        ]
        assert all(_ticket_status(ctx, target) == "open" for target in (closed, reassigned, normal))
        db.execute("UPDATE tickets SET status = 'closed' WHERE id = %s", (closed,))
        db.execute(
            "UPDATE tickets SET owner_user_id = %s WHERE id = %s", (peer.owner.user_id, reassigned)
        )
        for invalid in pending[:2]:
            assert _resume(ctx, invalid)["status"] == "rejected"
        assert _results(ctx) == 0
        assert _ticket_status(peer, reassigned) == "open"
        assert _resume(ctx, pending[2])["status"] == "approved"
        assert _resume(ctx, pending[2])["status"] == "already_approved"
        assert _ticket_status(ctx, normal) == "closed"
        assert _results(ctx) == 1


@pytest.mark.integration
def test_concurrent_approvals_write_one_ticket_and_result():
    url = database_url()
    store = get_rate_store()
    with psycopg.connect(url, autocommit=True) as db:
        ctx = _ctx(db, store, _seed_user(db))
        target = None
        try:
            draft = _draft(ctx)
            target = draft["id"]
            pending = _request(ctx, "submit_ticket", draft_id=target, revision=draft["revision"])
            assert _ticket_status(ctx, target) is None
            assert _results(ctx) == 0
            barrier = Barrier(2, timeout=10)

            def submit():
                with psycopg.connect(url) as connection:
                    barrier.wait()
                    return _resume(replace(ctx, connection=connection), pending)

            with ThreadPoolExecutor(max_workers=2) as pool:
                first, second = (pool.submit(submit) for _ in range(2))
                responses = [first.result(), second.result()]
            assert {item["status"] for item in responses} == {"approved", "already_approved"}
            assert responses[0]["result"] == responses[1]["result"]
            assert db.execute(
                "SELECT id FROM tickets WHERE tenant_id = %s AND owner_user_id = %s AND status = 'submitted'",
                (ctx.tenant_id, ctx.owner.user_id),
            ).fetchall() == [(target,)]
            assert _results(ctx) == 1
        finally:
            if target is not None:
                store.delete(tickets.draft_key(ctx.owner, target))
                db.execute(
                    "DELETE FROM events WHERE tenant_id = %s AND event_type = 'ticket_comment' "
                    "AND attributes->>'owner_user_id' = %s AND attributes->>'ticket_id' = %s",
                    (ctx.tenant_id, str(ctx.owner.user_id), str(target)),
                )
            scope = (ctx.tenant_id, ctx.owner.user_id)
            db.execute(
                "DELETE FROM ticket_approval_results WHERE tenant_id = %s AND owner_user_id = %s",
                scope,
            )
            db.execute("DELETE FROM tickets WHERE tenant_id = %s AND owner_user_id = %s", scope)
            db.execute("DELETE FROM users WHERE tenant_id = %s AND id = %s", scope)


@pytest.mark.integration
def test_approval_migration_downgrade_and_upgrade():
    path = (
        Path(__file__).resolve().parents[1]
        / "migrations/versions/0014_ticket_approval_idempotency.py"
    )
    migration = run_path(str(path))
    url = database_url().replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(url)
    try:
        with engine.connect() as db, db.begin() as transaction:
            schema = f"approval_test_{uuid4().hex}"
            db.exec_driver_sql(f"CREATE SCHEMA {schema}")
            db.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
            with Operations.context(MigrationContext.configure(db)):
                migration["upgrade"]()
                migration["downgrade"]()
                assert (
                    db.exec_driver_sql("SELECT to_regclass('ticket_approval_results')").scalar()
                    is None
                )
                migration["upgrade"]()
                columns = db.exec_driver_sql(
                    "SELECT column_name FROM information_schema.columns WHERE table_schema = %s "
                    "AND table_name = 'ticket_approval_results' AND is_nullable = 'NO'",
                    (schema,),
                ).scalars()
                assert {"tenant_id", "owner_user_id"} <= set(columns)
                assert (
                    db.exec_driver_sql(
                        "SELECT to_regclass('ticket_approval_results_tenant_thread_idx')"
                    ).scalar()
                    is not None
                )
            transaction.rollback()
    finally:
        engine.dispose()
