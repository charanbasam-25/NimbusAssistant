"""Deletion scope, repeat calls and transactional checkpoint cleanup."""

import json
import sqlite3
from contextlib import closing
from fnmatch import fnmatchcase
from uuid import uuid4

import psycopg
import pytest
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.postgres import PostgresSaver
from nimbus_api.agent.graph import postgres_checkpointer
from nimbus_api.config import database_url
from nimbus_api.forget import forget_user


class DraftStore:
    def __init__(self, keys=()):
        self.keys = set(keys)

    def scan_iter(self, *, match):
        for key in self.keys.copy():
            if fnmatchcase(key, match):
                yield key.encode()

    def delete(self, key):
        self.keys.remove(key.decode())
        return 1


class LocalDatabase(sqlite3.Connection):
    """Exercise the actual LIKE and owner predicates without services."""

    def transaction(self):
        return self

    def cursor(self, *, row_factory):
        return closing(super().cursor(factory=LocalCursor))

    def execute(self, sql, params=()):
        if sql.startswith("INSERT INTO events ("):
            request_id, counts, tenant = params
            params = (str(request_id), json.dumps(counts.obj), tenant)
        return super().cursor(factory=LocalCursor).execute(sql, params)


class LocalCursor(sqlite3.Cursor):
    def execute(self, sql, params=()):
        if "to_regclass" in sql:
            return super().execute("SELECT 'checkpoints'")
        return super().execute(sql.replace("%s", "?"), params)


class LocalSaver:
    def __init__(self, db):
        self.conn = db

    def delete_thread(self, thread):
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            self.conn.execute(f"DELETE FROM {table} WHERE thread_id = %s", (thread,))


def test_forget_scope_and_repeat():
    tenant, user = "tenant%_a", "user"
    scopes = [(tenant, user), (tenant, "user2"), ("tenant%_ab", user), ("tenantXXa", user)]
    threads = [f"{t}:{u}:thread" for t, u in scopes]
    drafts = [f"nimbus:ticket-draft:v2:{t}:R1:{u}:draft" for t, u in scopes]
    extra = f"nimbus:ticket-draft:v2:{tenant}:R2:{user}:draft"
    store = DraftStore([*drafts, extra])
    with closing(sqlite3.connect(":memory:", factory=LocalDatabase)) as db:
        db.execute("CREATE TABLE events (request_id, event_type, attributes, tenant_id)")
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            db.execute(f"CREATE TABLE {table} (thread_id)")
            db.executemany(f"INSERT INTO {table} VALUES (?)", [(t,) for t in threads])
        for table in ("query_log", "answer_feedback", "tickets", "ticket_approval_results"):
            db.execute(f"CREATE TABLE {table} (tenant_id, user_id)")
            db.executemany(f"INSERT INTO {table} VALUES (?, ?)", scopes)
        db.execute("INSERT INTO events VALUES ('id', 'ticket_comment', 'comment', ?)", (tenant,))
        db.commit()

        saver = LocalSaver(db)
        counts = forget_user(db, store, saver, tenant, user)
        assert counts == {"threads": 1, "drafts": 2, "query_log": 1, "answer_feedback": 1}
        zero = forget_user(db, store, saver, tenant, user)
        assert zero == dict.fromkeys(counts, 0)
        assert store.keys == set(drafts[1:])
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            assert set(db.execute(f"SELECT thread_id FROM {table}")) == {(t,) for t in threads[1:]}
        for table in ("query_log", "answer_feedback"):
            assert set(db.execute(f"SELECT * FROM {table}")) == set(scopes[1:])
        for table in ("tickets", "ticket_approval_results"):
            assert set(db.execute(f"SELECT * FROM {table}")) == set(scopes)
        assert db.execute("SELECT event_type, attributes FROM events").fetchall() == [
            ("ticket_comment", "comment"),
            ("user_data_forgotten", json.dumps(counts)),
            ("user_data_forgotten", json.dumps(zero)),
        ]


@pytest.mark.integration
def test_forget_real_checkpoints_and_feedback_cascade():
    url = database_url()
    with postgres_checkpointer(url):
        pass
    tenant, user = f"test%_{uuid4()}", uuid4()
    threads = [f"{tenant}:{user}:{uuid4()}" for _ in range(2)]
    others = [f"{tenant}:{uuid4()}:{uuid4()}", f"{tenant.replace('%_', 'xx')}:{user}:{uuid4()}"]
    with psycopg.connect(url) as db, db.transaction(force_rollback=True):
        saver = PostgresSaver(db)
        for thread in threads + others:
            config = {"configurable": {"thread_id": thread, "checkpoint_ns": ""}}
            checkpoint = empty_checkpoint()
            checkpoint["channel_values"] = {"history": ["private"]}
            checkpoint["channel_versions"] = {"history": "1"}
            saved = saver.put(config, checkpoint, {}, {"history": "1"})
            saver.put_writes(saved, [("history", "private")], "task")
        db.execute(
            "INSERT INTO users (id, email, password_hash, home_region, tenant_id) "
            "VALUES (%s, %s, 'fixture', 'R1', %s)",
            (user, f"{user}@example.test", tenant),
        )
        answer_id = db.execute(
            "INSERT INTO answer_feedback (tenant_id, user_id, persona, outcome) "
            "VALUES (%s, %s, 'R1', 'answered') RETURNING answer_id",
            (tenant, user),
        ).fetchone()[0]
        db.execute(
            "INSERT INTO trace_review (answer_id, tenant_id, question, answer, evidence, low_score) "
            "VALUES (%s, %s, 'private', 'private', '[]', false)",
            (answer_id, tenant),
        )
        counts = forget_user(db, DraftStore(), saver, tenant, user)
        assert counts == {"threads": 2, "drafts": 0, "query_log": 0, "answer_feedback": 1}
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            rows = db.execute(
                f"SELECT thread_id FROM {table} WHERE thread_id = ANY(%s)", (threads + others,)
            )
            assert {row[0] for row in rows} == set(others)
        assert (
            db.execute("SELECT 1 FROM trace_review WHERE answer_id = %s", (answer_id,)).fetchone()
            is None
        )
        event = db.execute(
            "SELECT attributes FROM events WHERE tenant_id = %s AND event_type = 'user_data_forgotten'",
            (tenant,),
        ).fetchone()
        assert event[0] == counts
