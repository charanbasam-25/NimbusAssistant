"""Optional Wix BM25 snapshots. Stale or unpublished scopes use live BM25."""

import json

import psycopg
from psycopg.rows import dict_row

from nimbus_api.access import PERSONA_ACCESS
from nimbus_api.config import database_url

TENANT = "wix"
REFRESH_LOCK = 2_019_072_521

BUILD_SQL = """
WITH visible AS MATERIALIZED (
    SELECT c.id, c.token_count, c.bm25_text
    FROM chunks c JOIN documents d ON c.document_id = d.id AND c.tenant_id = d.tenant_id
    WHERE d.tenant_id = 'wix' AND d.audience = ANY(%s) AND d.region = ANY(%s)
      AND NOT c.flagged
), corpus AS (
    SELECT count(*) AS n, avg(token_count) AS avg_len FROM visible
), frequency AS (
    SELECT c.id, c.token_count, w.lexeme,
           cardinality(w.positions) + cardinality(array_positions(w.weights, 'A')) AS tf,
           count(*) OVER (PARTITION BY w.lexeme) AS df
    FROM visible c CROSS JOIN LATERAL unnest(c.bm25_text) AS w
)
INSERT INTO wix_bm25_postings (scope, lexeme, chunk_id, contribution)
SELECT %s, lexeme, id, ln(1 + (n - df + 0.5) / (df + 0.5))
       * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * token_count / avg_len))
FROM frequency CROSS JOIN corpus
"""

LOOKUP_SQL = """
WITH ready AS MATERIALIZED (
    SELECT 1 FROM wix_bm25_version
    WHERE singleton AND generation = published_generation AND %s = ANY(published_scopes)
), scores AS (
    SELECT p.chunk_id, sum(p.contribution ORDER BY p.lexeme) AS score
    FROM ready CROSS JOIN wix_bm25_postings p
    WHERE p.scope = %s AND p.lexeme = ANY(tsvector_to_array(to_tsvector('english', %s)))
    GROUP BY p.chunk_id
)
SELECT hit.*
FROM ready
LEFT JOIN LATERAL (
    SELECT c.id::text AS chunk_id, d.id::text AS document_id, c.ordinal, c.heading,
           c.content, d.source_url, d.source_path, d.title, d.source_commit,
           c.embedding_input, c.content_hash, c.embedding_spec, c.processing,
           scores.score::float8 AS score,
           json_build_object('audience', d.audience, 'region', d.region) AS classification
    FROM scores JOIN chunks c ON c.id = scores.chunk_id
    JOIN documents d ON c.document_id = d.id AND c.tenant_id = d.tenant_id
    WHERE d.tenant_id = 'wix' AND d.audience = ANY(%s) AND d.region = ANY(%s)
      AND NOT c.flagged
    ORDER BY score DESC, d.source_path, c.ordinal, c.id LIMIT %s
) hit ON true
ORDER BY hit.score DESC, hit.source_path, hit.ordinal, hit.chunk_id
"""


def scope_key(audiences, regions):
    return json.dumps([sorted(audiences), sorted(regions)], separators=(",", ":"))


def lookup(connection, query, persona, limit):
    """Read version, scope and matches in one SQL statement."""
    audiences, regions = PERSONA_ACCESS[persona]
    scope = scope_key(audiences, regions)
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(LOOKUP_SQL, (scope, scope, query, audiences, regions, limit))
        rows = cursor.fetchall()
    if not rows:
        return None
    return [] if rows[0]["chunk_id"] is None else rows


def build_scope(db, scope, audiences, regions):
    db.execute(BUILD_SQL, (audiences, regions, scope))


def refresh() -> bool:
    """Publish atomically if the corpus stayed stable during the build."""
    scopes = {
        scope_key(audiences, regions): (audiences, regions)
        for audiences, regions in PERSONA_ACCESS.values()
    }
    try:
        with psycopg.connect(database_url()) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            locked = db.execute("SELECT pg_try_advisory_xact_lock(%s)", (REFRESH_LOCK,)).fetchone()[
                0
            ]
            if not locked:
                return False
            db.execute("DELETE FROM wix_bm25_postings")
            for scope, (audiences, regions) in scopes.items():
                build_scope(db, scope, audiences, regions)
            # A concurrent corpus write invalidates publication through a serialization failure.
            db.execute(
                """UPDATE wix_bm25_version
                   SET published_generation = generation, published_scopes = %s
                   WHERE singleton""",
                (list(scopes),),
            )
    except psycopg.errors.SerializationFailure:
        return False
    return True


def main():
    if not refresh():
        raise SystemExit(
            "Wix BM25 refresh did not publish. Retry after refresh or ingestion completes."
        )
    print("Published Wix BM25 postings for all configured scopes.")


if __name__ == "__main__":
    main()
