"""Consent, masking, review authorization and metrics for live traces."""

from contextlib import nullcontext
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from nimbus_api import main, trace_review
from nimbus_api.access import DEFAULT_TENANT
from nimbus_api.auth import TokenSettings, generate_keypair, issue_token
from nimbus_api.config import database_url
from nimbus_api.feedback import register_answer


def test_review_masking_removes_demo_emails_full_card_and_private_key():
    raw = "test@example.com card 4111 1111 1111 1111\n-----BEGIN PRIVATE KEY-----\nprivate\n-----END PRIVATE KEY-----"
    masked = trace_review.review_text(raw, 1000)
    assert masked == "[EMAIL] card [CARD]\n[SECRET]"
    assert trace_review.review_text("abcdef", 3) == "abc"


@pytest.mark.parametrize(("enabled", "consent"), [(False, True), (True, False), (True, True)])
def test_stream_capture_requires_server_enablement_and_per_request_consent(
    monkeypatch, enabled, consent
):
    from nimbus_api.llm import ChatLLM, FakeLLM

    monkeypatch.setenv("NIMBUS_GUEST_TENANT", "nimbus-cloud")

    class Connection:
        transaction = staticmethod(nullcontext)

    captured = []
    answer_id = uuid4()
    monkeypatch.setenv("TRACE_REVIEW_ENABLED", str(enabled))
    monkeypatch.setitem(main.app.dependency_overrides, main.get_db_connection, Connection)
    monkeypatch.setitem(main.app.dependency_overrides, main.check_answer_budget, lambda: "guest")
    monkeypatch.setitem(
        main.app.dependency_overrides,
        ChatLLM.from_env,
        lambda: FakeLLM("Private withheld draft [9]."),
    )
    monkeypatch.setattr(main, "register_answer", lambda *args: answer_id)
    monkeypatch.setattr(
        main,
        "search_answer_evidence",
        lambda *args, **kwargs: [
            {
                "number": 1,
                "source_path": "test.md",
                "source_url": "example",
                "chunk_id": "1",
                "heading": None,
                "score": 0.1,
                "content": "Example.",
            }
        ],
    )
    monkeypatch.setattr(trace_review, "capture", lambda *args: captured.append(args))
    response = TestClient(main.app).post(
        "/v1/answers/stream", json={"query": "Fixture question", "review_opt_in": consent}
    )
    assert response.status_code == 200
    assert "Private withheld draft" not in response.text
    assert len(captured) == int(enabled and consent)
    if captured:
        _, captured_id, question, result = captured[0]
        assert captured_id == answer_id
        assert question == "Fixture question"
        assert "Private withheld draft" not in result["answer"]


@pytest.mark.integration
def test_masked_review_is_admin_region_scoped_and_expires(monkeypatch):
    private, public = generate_keypair()
    settings = TokenSettings(public_key_pem=public, private_key_pem=private)
    monkeypatch.setattr(main, "get_token_settings", lambda: settings)
    admin, signed = uuid4(), uuid4()
    client = TestClient(main.app)
    sources = [{"number": 1, "content": "Contact support@example.org", "score": 0.1}]
    records = []

    def headers(account, role, region):
        return {"Authorization": f"Bearer {issue_token(settings, account, role, region)}"}

    reviewer = headers(admin, "admin", "R1")
    with psycopg.connect(database_url(), autocommit=True) as db:
        try:
            for user, role, region in [(admin, "admin", "R1"), (signed, "user", "R2")]:
                db.execute(
                    "INSERT INTO users (id,email,password_hash,role,home_region,tenant_id) "
                    "VALUES (%s,%s,'fixture',%s,%s,%s)",
                    (user, f"{user}@example.com", role, region, DEFAULT_TENANT),
                )
            for user, persona in [(None, "guest"), (str(signed), "R2"), (None, "guest")]:
                id_ = register_answer(db, user, persona, "answered", DEFAULT_TENANT)
                records.append(id_)
                trace_review.capture(
                    db,
                    id_,
                    "Question from test@example.com",
                    {"answer": "Try this. password=private", "sources": sources},
                )
            guest, other_region, expired = records
            db.execute(
                "UPDATE trace_review SET created_at = now() - interval '337 hours', "
                "expires_at = now() - interval '1 hour' WHERE answer_id = %s",
                (expired,),
            )
            response = client.get("/admin/trace-review", headers=reviewer)
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            traces = {item["answer_id"]: item for item in response.json()["traces"]}
            assert traces[str(guest)]["question"] == "Question from [EMAIL]"
            assert traces[str(guest)]["answer"] == "Try this. [SECRET]"
            assert traces[str(guest)]["evidence"][0]["text"] == "Contact [EMAIL]"
            assert str(other_region) not in traces and str(expired) not in traces
            assert client.get("/admin/trace-review").status_code == 401
            assert (
                client.get("/admin/trace-review", headers=headers(signed, "user", "R2")).status_code
                == 403
            )
            assert (
                client.get(
                    "/admin/trace-review", headers=headers(signed, "admin", "R2")
                ).status_code
                == 403
            )

            def judge(id_, outcome):
                return client.put(
                    f"/admin/trace-review/{id_}/judgment",
                    headers=reviewer,
                    json=outcome,
                )

            assert judge(guest, {"outcome": "fail"}).status_code == 422
            assert judge(other_region, {"outcome": "pass"}).status_code == 404
            assert judge(expired, {"outcome": "pass"}).status_code == 404
            before_metrics = client.get("/metrics").text
            assert (
                judge(guest, {"outcome": "fail", "failure_category": "bad_citation"}).status_code
                == 204
            )
            metrics = client.get("/metrics").text
            assert 'nimbus_trace_review_judged{outcome="fail"}' in metrics
            prefix = 'nimbus_trace_review_failures{category="bad_citation"} '
            previous_count, current_count = (
                float(
                    next(
                        line[len(prefix) :]
                        for line in payload.splitlines()
                        if line.startswith(prefix)
                    )
                )
                for payload in (before_metrics, metrics)
            )
            assert current_count == previous_count + 1
            assert str(guest) not in metrics and "Question from" not in metrics
            sql = (
                Path(trace_review.__file__).resolve().parents[4]
                / "infra/postgres/purge_trace_review.sql"
            ).read_text()
            delete = next(line for line in sql.splitlines() if line.startswith("DELETE"))
            db.execute(delete)
            assert (
                db.execute("SELECT 1 FROM trace_review WHERE answer_id = %s", (expired,)).fetchone()
                is None
            )
            assert db.execute(
                "SELECT 1 FROM trace_review WHERE answer_id = %s", (guest,)
            ).fetchone()
        finally:
            if records:
                db.execute("DELETE FROM answer_feedback WHERE answer_id = ANY(%s)", (records,))
            db.execute("DELETE FROM users WHERE id = ANY(%s)", ([admin, signed],))


@pytest.mark.integration
def test_weekly_sample_caps_at_twenty_and_prioritizes_feedback_abstention_and_low_score():
    with psycopg.connect(database_url()) as connection:
        for table in ("answer_feedback", "trace_review"):
            connection.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL)")
        priority = []
        for index in range(26):
            outcome = "abstained" if index == 1 else "answered"
            answer_id = register_answer(connection, None, "guest", outcome, DEFAULT_TENANT)
            if index == 0:
                connection.execute(
                    "UPDATE answer_feedback SET vote='unhelpful' WHERE answer_id=%s", (answer_id,)
                )
            if index < 3:
                priority.append(answer_id)
            trace_review.capture(
                connection,
                answer_id,
                "Synthetic question",
                {
                    "answer": "Synthetic answer",
                    "sources": [
                        {"number": 1, "content": "Fixture", "score": 0.2 if index == 2 else 0.8},
                    ],
                },
            )
        sample = trace_review.list_sample(connection, "R1")
        assert len(sample) == 20
        assert [item["answer_id"] for item in sample[:3]] == priority
