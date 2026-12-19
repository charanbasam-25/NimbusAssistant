"""Database checks run separately from the fast, service-free unit suite."""

from pathlib import Path

import psycopg
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

from nimbus_api.access import DEFAULT_TENANT
from nimbus_api.config import database_url

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.integration
def test_pgvector_schema_is_ready_after_alembic_upgrade() -> None:
    alembic_config = Config(str(ROOT / "apps" / "api" / "alembic.ini"))
    alembic_config.set_main_option("script_location", str(ROOT / "apps" / "api" / "migrations"))
    expected_head = ScriptDirectory.from_config(alembic_config).get_current_head()
    with psycopg.connect(database_url()) as connection:
        extensions = {
            row[0]
            for row in connection.execute(
                "SELECT extname FROM pg_extension WHERE extname = ANY(%s)",
                (["vector", "pgcrypto"],),
            )
        }
        user_region_nullable = connection.execute(
            """
            SELECT is_nullable = 'YES'
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'users'
              AND column_name = 'home_region'
            """
        ).fetchone()
        flagged_column = connection.execute(
            """
            SELECT is_nullable = 'NO' AND column_default IN ('false', 'false::boolean')
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'chunks' AND column_name = 'flagged'
            """
        ).fetchone()
        migration = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        embedding_type = connection.execute(
            """SELECT format_type(atttypid, atttypmod) FROM pg_attribute
               WHERE attrelid = 'chunks'::regclass AND attname = 'embedding'"""
        ).fetchone()
        email_index = connection.execute(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'users_email_lower_idx'"
        ).fetchone()

    assert extensions == {"vector", "pgcrypto"}
    assert user_region_nullable == (False,)
    assert flagged_column == (True,)
    assert migration == (expected_head,)
    assert embedding_type == ("vector(1024)",)
    assert email_index is not None
    assert "UNIQUE INDEX users_email_lower_idx" in email_index[0]
    assert "lower(email)" in email_index[0]


@pytest.mark.integration
def test_answer_feedback_scopes_votes_and_updates_in_place():
    from uuid import uuid4

    from nimbus_api.feedback import record_vote, register_answer

    owner, other = uuid4(), uuid4()
    with psycopg.connect(database_url()) as connection, connection.transaction(force_rollback=True):
        for user in (owner, other):
            connection.execute(
                "INSERT INTO users (id, email, password_hash, home_region, tenant_id) VALUES (%s,%s,%s,'R1',%s)",
                (user, f"{user}@test.invalid", "unused", DEFAULT_TENANT),
            )
        guest = register_answer(connection, None, "guest", "abstained", DEFAULT_TENANT)
        signed = register_answer(connection, str(owner), "R1", "answered", DEFAULT_TENANT)
        assert record_vote(connection, guest, None, "guest", "helpful", DEFAULT_TENANT) == (
            "helpful",
        )
        assert record_vote(connection, guest, str(owner), "R1", "unhelpful", DEFAULT_TENANT) is None
        assert record_vote(connection, signed, None, "guest", "unhelpful", DEFAULT_TENANT) is None
        assert (
            record_vote(connection, signed, str(other), "R1", "unhelpful", DEFAULT_TENANT) is None
        )
        assert (
            record_vote(connection, signed, str(owner), "R2", "unhelpful", DEFAULT_TENANT) is None
        )
        assert record_vote(connection, signed, str(owner), "R1", "helpful", DEFAULT_TENANT) == (
            "helpful",
        )
        assert record_vote(connection, signed, str(owner), "R1", "unhelpful", DEFAULT_TENANT) == (
            "unhelpful",
        )
        assert connection.execute(
            "SELECT vote FROM answer_feedback WHERE answer_id = %s", (signed,)
        ).fetchall() == [("unhelpful",)]


@pytest.mark.integration
def test_redis_admission_is_atomic_and_uses_a_shared_expiring_window(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from hashlib import sha256
    from uuid import uuid4

    from nimbus_api.rate_limit import answer_retry_after, get_rate_store

    identity = str(uuid4())
    store = get_rate_store()
    monkeypatch.setenv("ANSWER_GUEST_LIMIT", "4")
    monkeypatch.setenv("ANSWER_RATE_WINDOW_SECONDS", "60")
    digest = sha256(identity.encode()).hexdigest()
    key = f"nimbus:answer-limit:v1:guest:{digest}"
    try:
        with ThreadPoolExecutor(max_workers=8) as workers:
            retries = list(
                workers.map(lambda _: answer_retry_after(store, "guest", identity), range(12))
            )
        assert retries.count(0) == 4
        assert all(1 <= value <= 60 for value in retries if value)
        assert 0 < store.pttl(key) <= 60_000
        assert store.get(key) == b"4"
    finally:
        store.delete(key)
