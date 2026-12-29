"""Verify signed tenant scope using the real PostgreSQL queries."""

import math
import time
from uuid import uuid4

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from nimbus_api import dense, main, tickets, trace_review
from nimbus_api.access import DEFAULT_TENANT
from nimbus_api.auth import TokenSettings, generate_keypair, issue_token, verify_token
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.feedback import record_vote, register_answer


@pytest.fixture
def keys(monkeypatch):
    private, public = generate_keypair()
    settings = TokenSettings(private_key_pem=private, public_key_pem=public)
    monkeypatch.setattr(main, "get_token_settings", lambda: settings)
    return settings


@pytest.mark.parametrize("extra_claims", [{}, {"tenant_id": ""}, {"tenant_id": ["wix"]}])
def test_token_requires_valid_tenant_even_with_valid_signature(keys, extra_claims):
    now = int(time.time())
    token = jwt.encode(
        dict(
            sub="fixture",
            role="user",
            region="R1",
            iss=keys.issuer,
            aud=keys.audience,
            iat=now,
            exp=now + 60,
            **extra_claims,
        ),
        keys.private_key_pem,
        algorithm="EdDSA",
    )
    with pytest.raises(jwt.InvalidTokenError):
        verify_token(keys, token)


@pytest.mark.integration
def test_signed_scope_and_response_shape_for_every_ranker(keys, monkeypatch):
    monkeypatch.delenv("NIMBUS_GUEST_TENANT", raising=False)
    term = f"nimbus{uuid4().hex}"
    spec = {"model": "fixture"}
    vector = str([1.0] + [0.0] * 1023)
    monkeypatch.setattr(dense, "model_spec", lambda: spec)
    monkeypatch.setattr(dense, "embed", lambda inputs: [[1.0] + [0.0] * 1023])
    tenants = (f"test-a-{uuid4().hex}", f"test-b-{uuid4().hex}")
    settings = load_tenant_config("nimbus-cloud")
    monkeypatch.setattr(main, "load_tenant_config", lambda _: settings)

    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        documents = {}
        for tenant in (*tenants, "nimbus-cloud"):
            doc = db.execute(
                """
                INSERT INTO documents (tenant_id, source_url, source_commit, source_path, title,
                                       audience, region, content_hash)
                VALUES (%s, 'synthetic://fixture', 'fixture', %s, 'Fixture', 'public', 'global', %s)
                RETURNING id
                """,
                (tenant, term, term),
            ).fetchone()[0]
            documents[tenant] = str(doc)
            db.execute(
                """
                INSERT INTO chunks (tenant_id, document_id, ordinal, content, token_count,
                                    embedding_input, content_hash, embedding, embedding_spec)
                VALUES (%s, %s, 0, %s, 1, %s, %s, %s::vector, %s)
                """,
                (tenant, doc, term, term, term, vector, Jsonb(spec)),
            )

        with pytest.raises(psycopg.errors.ForeignKeyViolation), db.transaction():
            db.execute(
                """
                INSERT INTO chunks (tenant_id, document_id, ordinal, content, token_count,
                                    embedding_input, content_hash)
                VALUES (%s, %s, 1, %s, 1, %s, %s)
                """,
                (tenants[0], documents[tenants[1]], term, term, term),
            )

        for case, region, audience, flagged in (
            ("wrong-region", "R2", "internal", False),
            ("flagged", "global", "public", True),
        ):
            db.execute(
                """
                WITH doc AS (
                    INSERT INTO documents (tenant_id, source_url, source_commit, source_path,
                                           title, audience, region, content_hash)
                    VALUES (%s, 'synthetic://excluded', 'fixture', %s, 'Excluded', %s, %s, %s)
                    RETURNING id, tenant_id
                )
                INSERT INTO chunks (document_id, tenant_id, ordinal, content, token_count,
                                    embedding_input, content_hash, flagged)
                SELECT id, tenant_id, 0, %s, 1, %s, %s, %s FROM doc
                """,
                (tenants[0], f"{term}/{case}", audience, region, term, term, term, term, flagged),
            )

        monkeypatch.setitem(main.app.dependency_overrides, main.get_db_connection, lambda: db)
        with TestClient(main.app) as client:
            for tenant in (*tenants, None):
                token = (
                    issue_token(keys, uuid4(), "user", "R1", tenant_id=tenant) if tenant else None
                )
                headers = {"Authorization": f"Bearer {token}"} if token else {}
                expected = documents[tenant or "nimbus-cloud"]
                result_shapes = []
                modes = ("keyword", "dense", "bm25", "hybrid") if tenant else ("keyword", "bm25")
                for mode in modes:
                    response = client.post(
                        "/v1/retrieval/search", headers=headers, json={"query": term, "mode": mode}
                    )
                    assert response.status_code == 200, response.text
                    results = response.json()["results"]
                    assert [hit["document_id"] for hit in results] == [expected]
                    result_shapes.append(set(results[0]))
                    assert results[0]["record_id"] == f"{term}@fixture/0"
                    if mode == "bm25" and tenant:
                        assert results[0]["score"] == pytest.approx(math.log(4 / 3))
                assert all(shape == result_shapes[0] for shape in result_shapes)
            response = client.post("/v1/retrieval/search", json={"query": term, "tenant_id": "wix"})
            assert response.status_code == 422


@pytest.mark.integration
def test_ticket_feedback_and_review_scope_in_same_region():
    owner = uuid4()
    draft = uuid4()
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        db.execute(
            "INSERT INTO users (id, email, password_hash, home_region, tenant_id) "
            "VALUES (%s, %s, 'fixture', 'R1', 'wix')",
            (owner, f"{owner}@example.test"),
        )
        db.execute(
            """
            INSERT INTO tickets (id, owner_user_id, region, subject, category, body, submitted_at, tenant_id)
            VALUES (%s, %s, 'R1', 'Fixture', 'other', 'Fixture', now(), 'wix')
            """,
            (draft, owner),
        )
        wix = tickets.TicketOwner(owner, "R1", "fixture@example.test", "wix")
        other = tickets.TicketOwner(owner, "R1", wix.email)
        assert tickets.draft_key(wix, draft) != tickets.draft_key(other, draft)
        assert tickets.submitted_ticket(db, wix, draft)["id"] == draft
        assert tickets.submitted_ticket(db, other, draft) is None
        assert tickets.my_tickets(db, other) == []
        answer_id = register_answer(db, str(owner), "R1", "answered", "wix")
        assert record_vote(db, answer_id, str(owner), "R1", "helpful", DEFAULT_TENANT) is None
        assert record_vote(db, answer_id, str(owner), "R1", "helpful", "wix") == ("helpful",)
        trace_review.capture(
            db, answer_id, "Fixture question", {"answer": "Fixture", "sources": []}
        )
        judgment = trace_review.Judgment(outcome="pass")
        assert answer_id not in {row["answer_id"] for row in trace_review.list_sample(db, "R1")}
        assert answer_id in {row["answer_id"] for row in trace_review.list_sample(db, "R1", "wix")}
        assert trace_review.set_judgment(db, "R1", answer_id, judgment) is None
        assert trace_review.set_judgment(db, "R1", answer_id, judgment, "wix") == (answer_id,)
