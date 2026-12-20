"""PostgreSQL checks for the temporary public Wix postings lookup."""

from uuid import uuid4

import psycopg
import pytest
from nimbus_api.config import database_url
from nimbus_api.retrieval import search_bm25
from profile_wix_bm25 import precomputed_candidates, stage

pytestmark = pytest.mark.integration


@pytest.fixture
def db():
    with psycopg.connect(database_url()) as connection:
        for table in ("documents", "chunks"):
            connection.execute(
                f"CREATE TEMP TABLE {table} (LIKE public.{table} "
                "INCLUDING DEFAULTS INCLUDING GENERATED)"
            )
        yield connection
        connection.rollback()


def add_document(
    db,
    path,
    content,
    *,
    tenant="wix",
    audience="public",
    region="global",
    flagged=False,
):
    document_id = uuid4()
    db.execute(
        """INSERT INTO documents
           (id, tenant_id, source_url, source_commit, source_path, title, audience, region, content_hash)
           VALUES (%s, %s, 'synthetic://fixture', 'fixture', %s, 'Fixture', %s, %s, 'fixture')""",
        (document_id, tenant, path, audience, region),
    )
    db.execute(
        """INSERT INTO chunks
           (id, tenant_id, document_id, ordinal, content, token_count, embedding_input, content_hash, flagged)
           VALUES (%s, %s, %s, 0, %s, %s, %s, 'fixture', %s)""",
        (uuid4(), tenant, document_id, content, len(content.split()), content, flagged),
    )
    return document_id


def snapshot(db, query):
    return precomputed_candidates(db, query, 20)


def live(db, query):
    return search_bm25(db, query, "guest", 20, tenant_id="wix")


def assert_parity(cached, current):
    assert [row["chunk_id"] for row in cached] == [row["chunk_id"] for row in current]
    assert [row["score"] for row in cached] == pytest.approx(
        [row["score"] for row in current], abs=1e-10
    )


def rebuild(db):
    db.execute(
        "DROP TABLE pg_temp.wix_eval_scored, pg_temp.wix_eval_postings, pg_temp.wix_eval_corpus"
    )
    stage(db)


def test_insert_and_update_require_snapshot_rebuild(db):
    edited = add_document(db, "edited", "orchard harvest")
    add_document(db, "control", "orchard")
    stage(db)
    assert_parity(snapshot(db, "orchard"), live(db, "orchard"))

    add_document(db, "inserted", "waterfall")
    db.execute(
        "UPDATE chunks SET content = %s, token_count = 2 WHERE document_id = %s",
        ("waterfall canyon", edited),
    )
    assert {r["source_path"] for r in snapshot(db, "orchard")} == {"edited", "control"}
    assert {r["source_path"] for r in live(db, "orchard")} == {"control"}
    assert snapshot(db, "waterfall") == []
    assert {r["source_path"] for r in live(db, "waterfall")} == {"edited", "inserted"}

    rebuild(db)
    for query in ("orchard", "waterfall", "orchard canyon"):
        assert_parity(snapshot(db, query), live(db, query))


def test_snapshot_excludes_other_tenants_and_restricted_chunks_from_scores(db):
    add_document(db, "visible", "orchard")
    add_document(db, "control", "harvest")
    before = live(db, "orchard")
    add_document(db, "other-tenant", "orchard orchard", tenant="nimbus-cloud")
    add_document(db, "internal", "orchard orchard", audience="internal")
    add_document(db, "regional", "orchard orchard", region="R2")
    add_document(db, "flagged", "orchard orchard", flagged=True)
    stage(db)

    assert [row["source_path"] for row in snapshot(db, "orchard")] == ["visible"]
    assert_parity(snapshot(db, "orchard"), before)
    assert_parity(snapshot(db, "orchard"), live(db, "orchard"))


@pytest.mark.parametrize(
    "mutation", ["delete", "flag", "internal", "regional", "move_tenant"]
)
def test_access_revocation_hides_old_match_but_requires_rebuild_for_scores(
    db, mutation
):
    removed = add_document(db, "removed", "orchard orchard")
    add_document(db, "remaining", "orchard")
    add_document(db, "control", "harvest")
    stage(db)
    assert len(snapshot(db, "orchard")) == 2

    if mutation == "delete":
        db.execute("DELETE FROM chunks WHERE document_id = %s", (removed,))
        db.execute("DELETE FROM documents WHERE id = %s", (removed,))
    elif mutation == "flag":
        db.execute(
            "UPDATE chunks SET flagged = true WHERE document_id = %s", (removed,)
        )
    elif mutation == "internal":
        db.execute(
            "UPDATE documents SET audience = 'internal' WHERE id = %s", (removed,)
        )
    elif mutation == "regional":
        db.execute("UPDATE documents SET region = 'R2' WHERE id = %s", (removed,))
    else:
        db.execute(
            "UPDATE documents SET tenant_id = 'nimbus-cloud' WHERE id = %s", (removed,)
        )
        db.execute(
            "UPDATE chunks SET tenant_id = 'nimbus-cloud' WHERE document_id = %s",
            (removed,),
        )

    [cached] = snapshot(db, "orchard")
    [current] = live(db, "orchard")
    assert cached["source_path"] == current["source_path"] == "remaining"
    assert cached["score"] != pytest.approx(current["score"])

    rebuild(db)
    assert_parity(snapshot(db, "orchard"), live(db, "orchard"))
