"""Catalog routing checks and upgrade coverage on real Postgres."""

from pathlib import Path
from runpy import run_path
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from nimbus_api import tickets
from nimbus_api.agent import approval
from nimbus_api.config import database_url
from nimbus_api.rate_limit import get_rate_store
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError


@pytest.mark.parametrize(
    ("bad_field", "bad_value"),
    [
        ("category", "unknown-category"),
        ("queue", "invalid queue"),
        ("queue", "x" * 41),
    ],
)
def test_submission_rejects_invalid_catalog_routing_before_writes(
    monkeypatch, bad_field, bad_value
):
    owner = tickets.TicketOwner(uuid4(), "R1", "routing@example.test", "wix")
    topic = {"id": "other", "category": "other", "queue": "general", "fields": []}
    topic[bad_field] = bad_value
    revision = uuid4()
    monkeypatch.setattr(tickets, "submitted_ticket", lambda *args: None)
    monkeypatch.setattr(
        tickets,
        "load_draft",
        lambda *args: (
            "raw",
            {
                "revision": str(revision),
                "frozen": False,
                "topic_id": "other",
                "fields": {"subject": "Fixture", "description": "Fixture description"},
            },
        ),
    )
    monkeypatch.setattr(tickets, "get_topic", lambda *args: topic)

    # Neither fake has write methods. Routing failure must precede freezing or inserting.
    with pytest.raises(tickets.TicketRoutingError, match=f"Invalid ticket {bad_field}"):
        tickets.confirm_draft(object(), object(), owner, uuid4(), revision)


def test_submission_rejects_unknown_category_from_draft_fields(monkeypatch):
    owner = tickets.TicketOwner(uuid4(), "R1", "routing@example.test", "wix")
    revision = uuid4()
    monkeypatch.setattr(tickets, "submitted_ticket", lambda *args: None)
    monkeypatch.setattr(
        tickets,
        "load_draft",
        lambda *args: (
            "raw",
            {
                "revision": str(revision),
                "frozen": False,
                "topic_id": "other",
                "fields": {"subject": "Fixture", "description": "Fixture", "category": "unlisted"},
            },
        ),
    )
    with pytest.raises(tickets.HTTPException, match="Only editable catalog fields are accepted"):
        tickets.confirm_draft(object(), object(), owner, uuid4(), revision)


@pytest.mark.integration
def test_all_wix_catalog_topics_submit_after_approval():
    _, topics = tickets.catalog("wix")
    assert len(topics) == 13
    owner_id = uuid4()
    owner = tickets.TicketOwner(owner_id, "R1", f"{owner_id}@example.test", "wix")
    store = get_rate_store()
    draft_keys = []
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        db.execute(
            "INSERT INTO users (id, email, password_hash, home_region, tenant_id) "
            "VALUES (%s, %s, 'fixture', %s, %s)",
            (owner.user_id, owner.email, owner.region, owner.tenant_id),
        )
        ctx = approval.ApprovalContext(
            db,
            store,
            owner,
            owner.tenant_id,
            approval.new_thread_id(owner.tenant_id, owner.user_id),
        )
        try:
            for topic_id, topic in topics.items():
                fields = {
                    rule["name"]: rule["options"][0] if rule["type"] == "select" else "Fixture"
                    for rule in tickets.editable_fields(topic, owner.tenant_id)
                    if rule["required"]
                }
                draft = tickets.create_draft(
                    store, owner, tickets.DraftInput(topic_id=topic_id, fields=fields)
                )
                draft_keys.append(tickets.draft_key(owner, draft["id"]))
                proposed = approval.request_approval(
                    approval.ApprovalArgs(
                        action="submit_ticket",
                        draft_id=draft["id"],
                        revision=UUID(draft["revision"]),
                    ),
                    ctx,
                )
                assert proposed.ok, (topic_id, proposed.error)
                assert tickets.submitted_ticket(db, owner, draft["id"]) is None
                result = approval.resume_approval(
                    proposed.data["approval"],
                    {"approved": True, "revision": draft["revision"]},
                    ctx,
                )
                assert result["status"] == "approved", (topic_id, result)
                saved = tickets.submitted_ticket(db, owner, draft["id"])
                expected_queue = (
                    f"{topic['queue']}_r1" if topic.get("queue_per_region") else topic["queue"]
                )
                assert (saved["topic_id"], saved["category"], saved["queue"]) == (
                    topic_id,
                    topic["category"],
                    expected_queue,
                )
        finally:
            if draft_keys:
                store.delete(*draft_keys)


@pytest.mark.integration
def test_routing_migration_upgrade_downgrade_preserves_tickets():
    path = Path(__file__).resolve().parents[1] / "migrations/versions/0015_ticket_routing.py"
    migration = run_path(str(path))
    url = database_url().replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(url)
    try:
        with engine.connect() as db, db.begin() as transaction:
            schema = f"routing_test_{uuid4().hex}"
            db.exec_driver_sql(f"CREATE SCHEMA {schema}")
            db.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
            db.exec_driver_sql("""
                CREATE TABLE tickets (
                    category text NOT NULL CHECK (category IN
                        ('bug', 'how-to', 'access', 'billing', 'feature', 'security', 'other')),
                    queue text, topic_id text, region text
                )
            """)
            db.exec_driver_sql(
                "INSERT INTO tickets VALUES ('how-to', 'billing-R1', 'billing_refund', 'R1')"
            )
            with Operations.context(MigrationContext.configure(db)):
                migration["upgrade"]()
                assert db.exec_driver_sql("SELECT category, queue FROM tickets").one() == (
                    "how_to",
                    "billing_r1",
                )
                for category, queue in [("Bad", None), ("domain", "bad-queue")]:
                    with pytest.raises(IntegrityError), db.begin_nested():
                        db.exec_driver_sql(
                            "INSERT INTO tickets (category, queue) VALUES (%s, %s)",
                            (category, queue),
                        )
                db.exec_driver_sql(
                    "INSERT INTO tickets VALUES ('domain', 'domains', 'domains', 'R1')"
                )
                migration["downgrade"]()
                assert db.exec_driver_sql(
                    "SELECT category, queue FROM tickets ORDER BY category"
                ).all() == [
                    ("domain", "domains"),
                    ("how-to", "billing-R1"),
                ]
                with pytest.raises(IntegrityError), db.begin_nested():
                    db.exec_driver_sql("INSERT INTO tickets (category) VALUES ('domain')")
                migration["upgrade"]()
                assert db.exec_driver_sql(
                    "SELECT category, queue FROM tickets ORDER BY category"
                ).all() == [
                    ("domain", "domains"),
                    ("how_to", "billing_r1"),
                ]
            transaction.rollback()
    finally:
        engine.dispose()
