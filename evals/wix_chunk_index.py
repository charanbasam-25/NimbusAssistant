"""Build a private Wix tenant copy in the connection's temporary schema."""

import json
import sqlite3
from contextlib import closing

from ingest_wixqa import KB_PATH, EmbeddingCache, index_wix, map_article, write_article
from nimbus_api import bm25_postings
from nimbus_api.access import PERSONA_ACCESS
from nimbus_api.dense import model_spec
from run_retrieval_v2 import ROOT, WIX, checked_file, wix_coverage
from wix_headings import heading_chunks


def build(db, entry, cache_path):
    # The production SQL uses a literal 'wix' for postings. Shadow every table
    # on a dedicated connection so even those queries only see the copy.
    for table in ("documents", "chunks", "wix_bm25_postings", "wix_bm25_version"):
        db.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL)")
    db.execute("SET search_path = pg_temp, public")
    path = checked_file(ROOT, WIX, entry, KB_PATH)
    changed = 0
    with path.open() as source:
        for line in source:
            row = json.loads(line)
            article = map_article(row)
            chunks = heading_chunks(
                article.title, article.contents, row.get("html_content")
            )
            changed += any(c["heading"] != article.title for c in chunks)
            write_article(
                db,
                entry["revision"],
                article,
                chunks,
                parser_version="wix-html-headings-v1",
            )
    allowed, _ = wix_coverage(db, entry["revision"], 6221)
    count, flagged = db.execute(
        "SELECT count(*), count(*) FILTER (WHERE flagged) FROM chunks"
    ).fetchone()
    print(
        "Copy chunks, flagged, articles with section headings:",
        count,
        flagged,
        changed,
        flush=True,
    )
    with closing(sqlite3.connect(cache_path, uri=True)) as local:
        cache = EmbeddingCache(local)
        # Reuse only exact input and model matches from the local embedding cache.
        existing = ROOT / "data/processed/wixqa-embeddings.sqlite3"
        if existing.exists():
            local.execute(
                "ATTACH DATABASE ? AS original", (existing.as_uri() + "?mode=ro",)
            )
            local.execute(
                "INSERT OR IGNORE INTO embeddings SELECT * FROM original.embeddings"
            )
            local.commit()
        print(index_wix(db, cache, entry["revision"], model_spec()), flush=True)
    audiences, regions = PERSONA_ACCESS["guest"]
    scope = bm25_postings.scope_key(audiences, regions)
    bm25_postings.build_scope(db, scope, audiences, regions)
    db.execute("INSERT INTO wix_bm25_version VALUES (true, 0, 0, %s)", ([scope],))
    db.execute("ANALYZE chunks")
    db.execute("ANALYZE wix_bm25_postings")
    return allowed, (count, flagged, changed)
