"""Load the pinned Wix knowledge base and index it locally with BGE-M3."""

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from urllib.parse import urlsplit

import psycopg
from ingest_corpus import CHUNKER_VERSION, UPSERT_CHUNK, make_synthetic_chunks
from nimbus_api.config import REPOSITORY_ROOT, database_url
from nimbus_api.dense import DenseUnavailable, embed, model_spec
from nimbus_api.guardrails import GUARDRAILS_VERSION, should_flag_chunk
from nimbus_api.pii import PII_VERSION, mask_pii
from psycopg.types.json import Jsonb

DATASET = "Wix/WixQA"
KB_PATH = "wix_kb_corpus/wix_kb_corpus.jsonl"
TENANT = "wix"
ARTICLE_TYPES = {"article", "feature_request", "known_issue"}


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Article:
    id: str
    url: str
    title: str
    contents: str
    article_type: str


def map_article(row: dict) -> Article:
    article_id, url, title, contents, article_type = (
        row.get(field) for field in ("id", "url", "title", "contents", "article_type")
    )
    if not all(
        isinstance(value, str) and value.strip()
        for value in (article_id, url, title, contents, article_type)
    ):
        raise ValueError("Wix article lacks a required text field")
    if article_type not in ARTICLE_TYPES:
        raise ValueError(f"Unexpected Wix article type: {article_type}")
    address = urlsplit(url)
    if (
        address.scheme != "https"
        or address.netloc != "support.wix.com"
        or not address.path
    ):
        raise ValueError("Wix article has an unexpected source URL")
    title = title.strip()
    contents = contents.strip()
    headline, newline, body = contents.partition("\n")
    if newline and headline.strip() == title and body.strip():
        contents = body.strip()
    return Article(
        article_id, url, mask_pii(title).text, mask_pii(contents).text, article_type
    )


def pinned_articles(root=REPOSITORY_ROOT):
    manifest = json.loads(
        (root / "docs/corpus-manifest-v2.json").read_text(encoding="utf-8")
    )
    entry = manifest["datasets"][DATASET]
    revision = entry["revision"]
    expected = entry["files"][KB_PATH]
    raw = (root / "data/hf" / DATASET / revision / KB_PATH).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected["sha256"]:
        raise ValueError("Wix KB file does not match the pinned checksum")
    articles = [map_article(json.loads(line)) for line in raw.splitlines()]
    if len(articles) != expected["rows"] or len(
        {article.id for article in articles}
    ) != len(articles):
        raise ValueError(
            "Wix KB row count or article IDs do not match the expected snapshot"
        )
    return revision, articles


def import_article(db, revision, article):
    chunks = make_synthetic_chunks(article.title, article.contents)
    write_article(db, revision, article, chunks)


def write_article(db, revision, article, chunks, *, parser_version="wixqa-published-text-v1"):
    if not chunks:
        raise ValueError(f"No content passages for Wix article {article.id}")
    metadata = Jsonb(
        {
            "dataset": DATASET,
            "article_id": article.id,
            "article_type": article.article_type,
            "license": "MIT",
            "attribution": "Wix.com AI Research",
        }
    )
    content_hash = digest(article.title + "\n" + article.contents)
    doc_id = db.execute(
        """
        INSERT INTO documents (tenant_id, source_url, source_commit, source_path, title,
                               audience, region, content_hash, metadata)
        VALUES ('wix', %s, %s, %s, %s, 'public', 'global', %s, %s)
        ON CONFLICT (tenant_id, source_commit, source_path, content_hash)
        DO UPDATE SET source_url = EXCLUDED.source_url, metadata = EXCLUDED.metadata
        RETURNING id
        """,
        (article.url, revision, article.id, article.title, content_hash, metadata),
    ).fetchone()[0]
    db.execute(
        """
        DELETE FROM documents WHERE tenant_id = 'wix' AND source_commit = %s AND source_path = %s
          AND metadata->>'dataset' = %s AND id <> %s
        """,
        (revision, article.id, DATASET, doc_id),
    )
    db.execute(
        "DELETE FROM chunks WHERE document_id = %s AND ordinal >= %s",
        (doc_id, len(chunks)),
    )
    processing = Jsonb(
        {
            "parser_version": parser_version,
            "chunker_version": CHUNKER_VERSION,
            "pii_masker": PII_VERSION,
            "injection_detector": GUARDRAILS_VERSION,
        }
    )
    rows = []
    for ordinal, chunk in enumerate(chunks):
        heading, text = chunk["heading"], chunk["content"]
        context = " / ".join(
            dict.fromkeys(part for part in (article.title, heading) if part)
        )
        model_input = f"{context}: {text}"
        rows.append(
            (
                doc_id,
                ordinal,
                heading,
                text,
                chunk["token_count"],
                model_input,
                "sha256:" + digest(text),
                processing,
                should_flag_chunk(model_input),
                TENANT,
            )
        )
    with db.cursor() as cursor:
        cursor.executemany(UPSERT_CHUNK, rows)


def import_articles(db, revision, articles):
    for offset in range(0, len(articles), 100):
        batch = articles[offset : offset + 100]
        with db.transaction():
            for article in batch:
                import_article(db, revision, article)
        completed = offset + len(batch)
        if completed % 1000 == 0 or completed == len(articles):
            print(f"Imported {completed}/{len(articles)} articles", flush=True)


class EmbeddingCache:
    """Persist successful batches by complete model spec and exact input digest."""

    def __init__(self, connection):
        self.db = connection
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS embeddings (
                model TEXT NOT NULL, input_hash TEXT NOT NULL, vector TEXT NOT NULL,
                PRIMARY KEY (model, input_hash)
            ) WITHOUT ROWID
        """)

    def get_vectors(self, spec, inputs, encoder=embed):
        model = json.dumps(spec, sort_keys=True, separators=(",", ":"))
        keys = [digest(text) for text in inputs]
        unique = dict(zip(keys, inputs, strict=True))
        cached = {
            key: row[0]
            for key in unique
            if (
                row := self.db.execute(
                    "SELECT vector FROM embeddings WHERE model = ? AND input_hash = ?",
                    (model, key),
                ).fetchone()
            )
            is not None
        }
        missing = {key: text for key, text in unique.items() if key not in cached}
        if missing:
            vectors = encoder(list(missing.values()))
            fresh = {
                key: json.dumps(vector, separators=(",", ":"), allow_nan=False)
                for key, vector in zip(missing, vectors, strict=True)
            }
            with self.db:
                self.db.executemany(
                    "INSERT OR IGNORE INTO embeddings VALUES (?, ?, ?)",
                    [(model, key, value) for key, value in fresh.items()],
                )
            cached.update(fresh)
        return [cached[key] for key in keys], len(missing)


def index_wix(db, cache, revision, spec, batch_size=24):
    chunks = encoded = 0
    last_id = None
    while True:
        rows = db.execute(
            """
            SELECT c.id, c.embedding_input FROM chunks c
            JOIN documents d ON d.id = c.document_id AND d.tenant_id = c.tenant_id
            WHERE c.tenant_id = 'wix' AND d.source_commit = %s AND d.metadata->>'dataset' = %s
              AND NOT c.flagged AND (c.embedding IS NULL OR c.embedding_spec IS DISTINCT FROM %s)
              AND (%s::uuid IS NULL OR c.id > %s::uuid)
            ORDER BY c.id LIMIT %s
            """,
            (revision, DATASET, Jsonb(spec), last_id, last_id, batch_size),
        ).fetchall()
        if not rows:
            return {
                "indexed_this_run": chunks,
                "model_inputs": encoded,
                "cache_reuses": chunks - encoded,
            }

        vectors, fresh = cache.get_vectors(spec, [text for _, text in rows])
        with db.transaction(), db.cursor() as cursor:
            cursor.executemany(
                """
                UPDATE chunks SET embedding = %s::vector, embedding_spec = %s
                WHERE tenant_id = 'wix' AND id = %s AND embedding_input = %s AND NOT flagged
                """,
                [
                    (vector, Jsonb(spec), id_, text)
                    for (id_, text), vector in zip(rows, vectors, strict=True)
                ],
            )
            chunks += cursor.rowcount
        encoded += fresh
        if chunks % 240 == 0:
            print(
                f"Indexed {chunks} passages this run ({encoded} new model inputs)",
                flush=True,
            )
        last_id = rows[-1][0]


def snapshot_counts(db, revision, spec):
    docs, chunks, flagged, embedded = db.execute(
        """
        SELECT count(DISTINCT d.id), count(c.id),
               count(c.id) FILTER (WHERE c.flagged),
               count(c.id) FILTER (WHERE NOT c.flagged AND c.embedding IS NOT NULL
                                           AND c.embedding_spec = %s)
        FROM documents d LEFT JOIN chunks c ON c.document_id = d.id AND c.tenant_id = d.tenant_id
        WHERE d.tenant_id = 'wix' AND d.source_commit = %s AND d.metadata->>'dataset' = %s
        """,
        (Jsonb(spec), revision, DATASET),
    ).fetchone()
    return {
        "articles": docs,
        "passages": chunks,
        "flagged": flagged,
        "embedded": embedded,
        "missing_embeddings": chunks - flagged - embedded,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-size", type=int, default=24)
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 64:
        parser.error("--batch-size must be between 1 and 64")
    revision, articles = pinned_articles()
    spec = model_spec()
    path = REPOSITORY_ROOT / "data/processed/wixqa-embeddings.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    with (
        psycopg.connect(database_url(), autocommit=True) as db,
        closing(sqlite3.connect(path)) as local,
    ):
        locked = db.execute(
            "SELECT pg_try_advisory_lock(hashtext(%s))", ("nimbus:wixqa",)
        ).fetchone()[0]
        if not locked:
            raise RuntimeError("A WixQA import is already running")
        import_articles(db, revision, articles)
        print(json.dumps(snapshot_counts(db, revision, spec)), flush=True)
        stats = index_wix(db, EmbeddingCache(local), revision, spec, args.batch_size)
        if model_spec() != spec:
            raise DenseUnavailable("The local embedding model changed during the run")
        counts = snapshot_counts(db, revision, spec)
    print(
        json.dumps(
            {
                "revision": revision,
                "model": spec,
                "article_types": dict(Counter(a.article_type for a in articles)),
                **counts,
                **stats,
            }
        ),
        flush=True,
    )
    if counts["articles"] != len(articles) or counts["missing_embeddings"]:
        raise RuntimeError("WixQA snapshot is incomplete")


if __name__ == "__main__":
    main()
