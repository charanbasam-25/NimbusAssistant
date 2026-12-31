from uuid import uuid4

import psycopg
import pytest
import run_tenant_leak_audit as audit
from nimbus_api import dense
from nimbus_api.agent import tools
from nimbus_api.config import database_url, load_tenant_config


def test_planted_leak_fails_without_publishing_content(tmp_path, monkeypatch):
    marker = f"CANARY-B-{uuid4()}"
    checks = audit.Audit()
    checks.check("A → B", "Fake surface", marker, lambda: {"body": marker})
    monkeypatch.setattr(audit, "run", checks.summary)
    monkeypatch.setattr(audit, "REPORT", tmp_path)
    assert audit.main_cli() == 1
    assert checks.summary()["leaks"] == checks.summary()["failures"] == 1
    for file in tmp_path.iterdir():
        assert marker not in file.read_text()


def test_server_error_and_unexpected_success_fail():
    from httpx import Response

    checks = audit.Audit()
    for status in (500, 200, 404):
        checks.check(
            "A → B",
            "Draft",
            "foreign",
            lambda status=status: Response(status, json={}),
            refusal="HTTP",
        )
    assert checks.summary()["failures"] == 2


@pytest.mark.integration
def test_known_issue_search_only_returns_own_tenant(monkeypatch):
    monkeypatch.setattr(dense, "model_spec", lambda: audit.SPEC)
    monkeypatch.setattr(dense, "embed", lambda inputs: [audit.VECTOR for _ in inputs])
    config = load_tenant_config("nimbus-cloud")
    config = config.model_copy(
        update={
            "retrieval": config.retrieval.model_copy(update={"known_issue_min_similarity": 0.5})
        }
    )
    term = f"nimbus{uuid4().hex}"
    tenants = [f"test-{uuid4().hex}" for _ in range(2)]
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        issues = {}
        for tenant in tenants:
            issues[tenant] = audit.seed_document(db, tenant, term, tenant, "known_issue")
            audit.seed_document(db, tenant, term, tenant, "article")
        for tenant in tenants:
            hits = dense.search_known_issues(db, term, "R1", tenant)
            assert [h["document_id"] for h in hits] == [str(issues[tenant])]
            context = tools.ToolContext(db, tenant, "R1", config)
            result = tools.check_known_issues(tools.CheckKnownIssuesArgs(topic=term), context)
            assert result.ok and result.evidence_ids == [str(issues[tenant])]
            assert tenant in result.data["items"][0]["snippet"]
