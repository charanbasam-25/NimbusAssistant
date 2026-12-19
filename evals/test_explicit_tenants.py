from contextlib import nullcontext
from uuid import uuid4

import psycopg
import pytest
from ingest_corpus import ROOT, ingest, ingest_synthetic
from nimbus_api.access import DEFAULT_TENANT
from nimbus_api.config import database_url, load_tenant_config

from scripts.seed_users import upsert_user

TENANT_TABLES = {
    "users",
    "documents",
    "chunks",
    "tickets",
    "events",
    "query_log",
    "answer_feedback",
    "trace_review",
}


def test_wix_and_nimbus_cloud_default_search_configuration():
    wix = load_tenant_config("wix").retrieval
    cloud = load_tenant_config(DEFAULT_TENANT).retrieval
    assert (
        wix.search_mode,
        wix.hybrid_candidate_depth,
        wix.weights.dense,
        wix.weights.bm25,
    ) == (
        "hybrid",
        40,
        0.5,
        0.5,
    )
    assert (cloud.search_mode, cloud.answer_mode) == ("keyword", "dense")


@pytest.mark.integration
def test_tenant_is_required_and_no_column_has_a_database_default():
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        columns = db.execute(
            """
            SELECT table_name, is_nullable, column_default FROM information_schema.columns
            WHERE table_schema = 'public' AND column_name = 'tenant_id'
              AND table_name = ANY(%s)
            """,
            (list(TENANT_TABLES),),
        ).fetchall()
        assert set(columns) == {(table, "NO", None) for table in TENANT_TABLES}
        with (
            pytest.raises(psycopg.errors.NotNullViolation) as excinfo,
            db.transaction(),
        ):
            db.execute(
                "INSERT INTO users (email, password_hash, home_region) VALUES (%s,'fixture','R1')",
                (f"{uuid4()}@test.invalid",),
            )
        assert excinfo.value.diag.column_name == "tenant_id"
        row = db.execute(
            """
            INSERT INTO users (email, password_hash, home_region, tenant_id)
            VALUES (%s, 'fixture', 'R1', 'wix') RETURNING tenant_id
            """,
            (f"{uuid4()}@test.invalid",),
        ).fetchone()
        assert row == ("wix",)


@pytest.mark.integration
def test_seed_cannot_overwrite_email_owned_by_another_tenant():
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        email = f"{uuid4()}@test.invalid"
        id_ = upsert_user(db, email, "original", "user", "R1", "wix")
        with pytest.raises(ValueError, match="different tenant"):
            upsert_user(db, email.upper(), "attempted", "admin", "R2", DEFAULT_TENANT)
        assert db.execute(
            "SELECT tenant_id, password_hash, role, home_region FROM users WHERE id = %s",
            (id_,),
        ).fetchone() == ("wix", "original", "user", "R1")
        assert upsert_user(db, email.upper(), "updated", "user", "R1", "wix") == id_


@pytest.mark.integration
def test_legacy_imports_assign_document_and_chunk_tenants(monkeypatch, tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "example.md").write_text(
        "---\ntitle: Example\n---\n\nUse the public reference.", encoding="utf-8"
    )
    fixture = {
        "corpus_name": "Fixture",
        "source_repository": "fixture",
        "source_commit": "fixture",
        "documentation_root": "docs",
        "default_access_tags": {"audience": "public", "region": "global"},
        "license": "fixture",
    }

    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        db.execute("CREATE TEMP TABLE documents (LIKE public.documents INCLUDING ALL)")
        db.execute("CREATE TEMP TABLE chunks (LIKE public.chunks INCLUDING ALL)")
        monkeypatch.setattr(psycopg, "connect", lambda _: nullcontext(db))
        assert ingest(tmp_path, fixture)["documents_loaded"] == 1
        assert (
            ingest_synthetic(ROOT / "data/synthetic/manifest.json")["documents_loaded"]
            > 0
        )
        assert db.execute(
            """
            SELECT DISTINCT c.tenant_id, d.tenant_id
            FROM chunks c JOIN documents d ON d.id=c.document_id
            """
        ).fetchall() == [(DEFAULT_TENANT, DEFAULT_TENANT)]
