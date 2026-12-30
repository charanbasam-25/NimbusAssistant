"""Verify serving snapshots with committed writes from separate connections."""

from importlib.util import module_from_spec, spec_from_file_location
from uuid import uuid4

import psycopg
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from nimbus_api import bm25_postings, main
from nimbus_api.auth import TokenSettings, generate_keypair, issue_token
from nimbus_api.config import database_url
from nimbus_api.retrieval import search_bm25
from psycopg.conninfo import make_conninfo
from run_retrieval_v2 import ROOT
from sqlalchemy import create_engine
from test_profile_wix_bm25 import add_document, assert_parity

pytestmark = pytest.mark.integration


@pytest.fixture
def scoped_database(monkeypatch):
    schema = f"test_wix_bm25_{uuid4().hex}"
    conninfo = make_conninfo(database_url(), options=f"-c search_path={schema},public")
    with psycopg.connect(database_url(), autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            engine = create_engine(
                "postgresql+psycopg://", creator=lambda: psycopg.connect(conninfo)
            )
            try:
                with engine.begin() as db:
                    for table in ("documents", "chunks"):
                        db.exec_driver_sql(
                            f"CREATE TABLE {schema}.{table} (LIKE public.{table} "
                            "INCLUDING DEFAULTS INCLUDING GENERATED)"
                        )
                    spec = spec_from_file_location(
                        "postings_test_migration",
                        ROOT / "apps/api/migrations/versions/0013_wix_bm25_postings.py",
                    )
                    migration = module_from_spec(spec)
                    spec.loader.exec_module(migration)
                    with Operations.context(MigrationContext.configure(db)):
                        migration.upgrade()
            finally:
                engine.dispose()
            monkeypatch.setattr(bm25_postings, "database_url", lambda: conninfo)
            monkeypatch.setenv("WIX_BM25_POSTINGS_ENABLED", "1")
            yield conninfo
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def test_committed_writes_invalidate_and_refresh(scoped_database):
    with (
        psycopg.connect(scoped_database) as writer,
        psycopg.connect(scoped_database) as reader,
    ):
        changed = add_document(writer, "changed", "orchard")
        add_document(writer, "remaining", "orchard harvest")
        writer.commit()
        assert bm25_postings.refresh()
        assert len(bm25_postings.lookup(reader, "orchard", "guest", 20)) == 2

        writer.execute(
            "UPDATE chunks SET content = 'waterfall' WHERE document_id = %s", (changed,)
        )
        assert len(bm25_postings.lookup(reader, "orchard", "guest", 20)) == 2
        writer.commit()
        assert bm25_postings.lookup(reader, "orchard", "guest", 20) is None
        assert [
            hit["source_path"]
            for hit in search_bm25(reader, "orchard", "guest", tenant_id="wix")
        ] == ["remaining"]
        assert [
            hit["source_path"]
            for hit in search_bm25(reader, "waterfall", "guest", tenant_id="wix")
        ] == ["changed"]

        assert bm25_postings.refresh()
        for query in ("orchard", "waterfall", "missing"):
            cached = bm25_postings.lookup(reader, query, "guest", 20)
            with pytest.MonkeyPatch.context() as mp:
                mp.delenv("WIX_BM25_POSTINGS_ENABLED")
                assert_parity(
                    cached, search_bm25(reader, query, "guest", tenant_id="wix")
                )


def test_writer_during_refresh_preserves_live_fallback(scoped_database, monkeypatch):
    with (
        psycopg.connect(scoped_database) as writer,
        psycopg.connect(scoped_database) as reader,
    ):
        add_document(writer, "before", "orchard")
        writer.commit()
        assert bm25_postings.refresh()

        add_document(writer, "added", "orchard")
        writer.commit()
        build = bm25_postings.build_scope
        intervened = False

        def build_with_writer(db, *args):
            nonlocal intervened
            build(db, *args)
            if not intervened:
                intervened = True
                add_document(writer, "during", "orchard")
                writer.commit()
                assert bm25_postings.lookup(reader, "orchard", "guest", 20) is None
                assert (
                    len(search_bm25(reader, "orchard", "guest", tenant_id="wix")) == 3
                )

        with monkeypatch.context() as mp:
            mp.setattr(bm25_postings, "build_scope", build_with_writer)
            assert not bm25_postings.refresh()

        assert bm25_postings.lookup(reader, "orchard", "guest", 20) is None
        assert bm25_postings.refresh()
        assert len(bm25_postings.lookup(reader, "orchard", "guest", 20)) == 3


def test_signed_scope_is_preserved_before_and_after_revocation(
    scoped_database, monkeypatch
):
    private, public = generate_keypair()
    keys = TokenSettings(private_key_pem=private, public_key_pem=public)
    monkeypatch.setattr(main, "get_token_settings", lambda: keys)
    with (
        psycopg.connect(scoped_database) as writer,
        psycopg.connect(scoped_database) as reader,
    ):
        restricted = add_document(
            writer, "wix-r1", "orchard", audience="internal", region="R1"
        )
        add_document(writer, "wix-public", "orchard")
        add_document(writer, "cloud-public", "orchard", tenant="nimbus-cloud")
        writer.commit()
        assert bm25_postings.refresh()
        monkeypatch.setitem(
            main.app.dependency_overrides, main.get_db_connection, lambda: reader
        )

        def results(client, tenant, region):
            token = issue_token(keys, uuid4(), "user", region, tenant_id=tenant)
            response = client.post(
                "/v1/retrieval/search",
                headers={"Authorization": f"Bearer {token}"},
                json={"query": "orchard", "mode": "bm25"},
            )
            assert response.status_code == 200, response.text
            return {row["source_path"] for row in response.json()["results"]}

        with TestClient(main.app) as client:
            assert results(client, "wix", "R1") == {"wix-r1", "wix-public"}
            assert results(client, "wix", "R2") == {"wix-public"}
            assert results(client, "nimbus-cloud", "R1") == {"cloud-public"}
            writer.execute(
                "UPDATE documents SET region = 'R2' WHERE id = %s", (restricted,)
            )
            writer.commit()
            assert results(client, "wix", "R1") == {"wix-public"}
            assert results(client, "wix", "R2") == {"wix-r1", "wix-public"}
            assert bm25_postings.refresh()
            assert results(client, "wix", "R1") == {"wix-public"}
            assert results(client, "nimbus-cloud", "R1") == {"cloud-public"}


def test_article_score_answers_obey_signed_scopes(scoped_database, monkeypatch):
    from nimbus_api import hybrid
    from nimbus_api.config import load_tenant_config
    from nimbus_api.llm import ChatLLM, FakeLLM

    private, public = generate_keypair()
    keys = TokenSettings(private_key_pem=private, public_key_pem=public)
    monkeypatch.setattr(main, "get_token_settings", lambda: keys)
    # These fixtures exercise real BM25 without a full vector corpus.
    monkeypatch.setattr(hybrid, "dense_candidates", lambda *a, **k: [])
    monkeypatch.delenv("WIX_BM25_POSTINGS_ENABLED")
    config = load_tenant_config("wix")
    ranker = config.retrieval.model_copy(update={"answer_mode": "hybrid-article-score"})
    monkeypatch.setattr(
        main,
        "load_tenant_config",
        lambda _: config.model_copy(update={"retrieval": ranker}),
    )
    overrides = main.app.dependency_overrides
    monkeypatch.setitem(overrides, main.check_answer_budget, lambda: "signed_in")
    monkeypatch.setitem(
        overrides, ChatLLM.from_env, lambda: FakeLLM("Orchard guidance [1].")
    )
    with (
        psycopg.connect(scoped_database) as writer,
        psycopg.connect(scoped_database) as reader,
    ):
        restricted = add_document(
            writer, "wix-r1", "orchard", audience="internal", region="R1"
        )
        add_document(writer, "wix-public", "orchard")
        add_document(writer, "cloud-public", "orchard", tenant="nimbus-cloud")
        writer.commit()
        assert bm25_postings.refresh()
        monkeypatch.setitem(overrides, main.get_db_connection, lambda: reader)

        def results(client, tenant, region):
            token = issue_token(keys, uuid4(), "user", region, tenant_id=tenant)
            response = client.post(
                "/v1/answers",
                headers={"Authorization": f"Bearer {token}"},
                json={"query": "orchard"},
            )
            assert response.status_code == 200, response.text
            return {row["source_path"] for row in response.json()["sources"]}

        with TestClient(main.app) as client:
            assert results(client, "wix", "R1") == {"wix-r1", "wix-public"}
            assert results(client, "wix", "R2") == {"wix-public"}
            assert results(client, "nimbus-cloud", "R1") == {"cloud-public"}
            writer.execute(
                "UPDATE documents SET region = 'R2' WHERE id = %s", (restricted,)
            )
            writer.commit()
            assert results(client, "wix", "R1") == {"wix-public"}
            assert results(client, "wix", "R2") == {"wix-r1", "wix-public"}


def test_reranker_only_receives_visible_chunks(scoped_database, monkeypatch):
    from nimbus_api import reranker
    from nimbus_api.config import load_tenant_config
    from nimbus_api.hybrid import rank_answer_candidates

    settings = load_tenant_config("wix").retrieval.model_copy(
        update={"answer_mode": "bm25", "rerank": "bge-v2-m3"}
    )
    with psycopg.connect(scoped_database) as db:
        for path in ("a", "b"):
            add_document(db, path, "orchard")
        add_document(db, "other", "orchard", tenant="nimbus-cloud")
        add_document(db, "internal", "orchard", audience="internal")
        add_document(db, "regional", "orchard", region="R1")
        add_document(db, "flagged", "orchard", flagged=True)

        def scores(name, query, passages, cap):
            assert [h["source_path"] for h in passages] == ["a", "b"]
            return [0, 1]

        monkeypatch.setattr(reranker, "score_passages", scores)
        hits = rank_answer_candidates(db, "orchard", "guest", "wix", settings, 20)
        assert [h["source_path"] for h in hits] == ["b", "a"]


@pytest.mark.parametrize("mode", ["rewrite", "fuse", "hyde"])
def test_query_rewrite_preserves_guest_scope(scoped_database, monkeypatch, mode):
    from nimbus_api import hybrid
    from nimbus_api.config import load_tenant_config

    settings = load_tenant_config("wix").retrieval.model_copy(update={"query_rewrite": mode})
    monkeypatch.setattr(hybrid, "dense_candidates", lambda *args, **kwargs: [])
    with psycopg.connect(scoped_database) as db:
        add_document(db, "public", "orchard apples")
        add_document(db, "other", "orchard apples", tenant="nimbus-cloud")
        add_document(db, "internal", "orchard apples", audience="internal")
        add_document(db, "regional", "orchard apples", region="R1")
        add_document(db, "flagged", "orchard apples", flagged=True)
        order, hits = hybrid.rewritten_articles(
            db, "orchard", "guest", "wix", settings, 40, generator=lambda *_: "apples"
        )
        assert order == ["public"]
        assert [hit["source_path"] for hit in hits] == ["public"]
