import json
import sqlite3
from contextlib import closing
from uuid import uuid4

import psycopg
import pytest
from ingest_wixqa import (
    DATASET,
    KB_PATH,
    EmbeddingCache,
    digest,
    import_article,
    index_wix,
    map_article,
    pinned_articles,
    snapshot_counts,
)
from nimbus_api.config import database_url


def fixture_row(article_type, id_="test-id"):
    return {
        "id": id_,
        "url": "https://support.wix.com/en/article/fixture",
        "title": "Fixture",
        "contents": "Fixture\n\nContact person@example.test for the setup guide.",
        "article_type": article_type,
        "html_content": "<p>Alternate source field</p>",
        "answer": "Evaluation-only field",
    }


@pytest.mark.parametrize("article_type", ["article", "feature_request", "known_issue"])
def test_map_published_wix_records(article_type):
    article = map_article(fixture_row(article_type))
    assert article.id == "test-id"
    assert article.url == "https://support.wix.com/en/article/fixture"
    assert article.title == "Fixture"
    assert article.article_type == article_type
    assert article.contents.startswith("Contact ")
    assert "person@example.test" not in article.contents
    assert "Evaluation-only" not in article.contents
    assert "Alternate source" not in article.contents


def test_snapshot_rejects_modified_download(tmp_path):
    revision = "test-revision"
    content = json.dumps(fixture_row("article"))
    target = tmp_path / "data/hf" / DATASET / revision / KB_PATH
    target.parent.mkdir(parents=True)
    target.write_text(content, encoding="utf-8")
    manifest = tmp_path / "docs/corpus-manifest-v2.json"
    manifest.parent.mkdir()
    manifest.write_text(
        json.dumps(
            {
                "datasets": {
                    DATASET: {
                        "revision": revision,
                        "files": {KB_PATH: {"sha256": digest(content), "rows": 1}},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    assert len(pinned_articles(tmp_path)[1]) == 1
    target.write_text(content + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="pinned checksum"):
        pinned_articles(tmp_path)


def test_cache_persists_and_distinguishes_model_digest_and_input(tmp_path):
    path = tmp_path / "cache.sqlite3"
    calls = []

    def encoder(inputs):
        calls.append(inputs)
        return [[1.0] for _ in inputs]

    spec = {"model": "fixture", "digest": "first", "dimensions": 1}
    with closing(sqlite3.connect(path)) as db:
        results, fresh = EmbeddingCache(db).get_vectors(
            spec, ["title A: body"] * 2, encoder
        )
        assert len(results) == 2
        assert fresh == 1
    with closing(sqlite3.connect(path)) as db:
        cache = EmbeddingCache(db)
        assert cache.get_vectors(spec, ["title A: body"], encoder) == (["[1.0]"], 0)
        cache.get_vectors(spec, ["title B: body"], encoder)
        cache.get_vectors({**spec, "digest": "second"}, ["title A: body"], encoder)
    assert calls == [["title A: body"], ["title B: body"], ["title A: body"]]


@pytest.mark.integration
def test_import_is_idempotent_and_keeps_original_wix_id():
    record = fixture_row("known_issue", str(uuid4()))
    article = map_article(record)
    revision = f"fixture-{uuid4()}"
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        import_article(db, revision, article)
        import_article(db, revision, article)
        rows = db.execute(
            """
            SELECT d.source_path, d.metadata->>'article_id', d.metadata->>'article_type',
                   d.tenant_id, d.audience, d.region, c.tenant_id, c.content
            FROM documents d JOIN chunks c ON d.id = c.document_id
            WHERE d.source_commit = %s
            """,
            (revision,),
        ).fetchall()
        assert len(rows) == 1
        assert rows[0][:7] == (
            article.id,
            article.id,
            "known_issue",
            "wix",
            "public",
            "global",
            "wix",
        )
        assert "person@example.test" not in rows[0][7]


@pytest.mark.integration
def test_reindex_restores_missing_vector_from_saved_cache(tmp_path):
    article = map_article(fixture_row("article", str(uuid4())))
    revision = f"fixture-{uuid4()}"
    spec = {"model": "fixture", "digest": "fixture", "dimensions": 1024}
    path = tmp_path / "restorable.sqlite3"
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        import_article(db, revision, article)
        text = db.execute(
            """
            SELECT c.embedding_input FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE d.source_commit = %s AND d.tenant_id = 'wix'
            """,
            (revision,),
        ).fetchone()[0]
        with closing(sqlite3.connect(path)) as local:
            cache = EmbeddingCache(local)
            cache.get_vectors(spec, [text], lambda _: [[1.0] + [0.0] * 1023])
        with closing(sqlite3.connect(path)) as local:
            restored = index_wix(db, EmbeddingCache(local), revision, spec)
        assert restored == {"indexed_this_run": 1, "model_inputs": 0, "cache_reuses": 1}
        assert snapshot_counts(db, revision, spec)["missing_embeddings"] == 0
