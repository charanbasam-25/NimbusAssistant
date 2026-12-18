"""Experimental BM25 passage ranking on the caller's visible corpus."""

from nimbus_api.access import DEFAULT_TENANT, PERSONA_ACCESS
from psycopg.rows import dict_row


def search_bm25(connection, query, persona, limit=20):
    audiences, regions = PERSONA_ACCESS[persona]
    # Keep document frequencies, mean length, and returned text in the same access scope.
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            WITH eligible AS MATERIALIZED (
                SELECT c.id, c.document_id, c.ordinal, c.token_count,
                       setweight(to_tsvector('english', coalesce(c.heading, '')), 'A')
                       || c.search_text AS vec
                FROM chunks c JOIN documents d ON d.id = c.document_id
                WHERE NOT c.flagged AND d.audience = ANY(%s) AND d.region = ANY(%s) AND d.tenant_id = %s
            ), corpus AS (
                SELECT count(*) AS n, avg(token_count) AS avg_len FROM eligible
            ), matches AS (
                SELECT e.id, e.token_count, w.lexeme,
                       cardinality(w.positions) + cardinality(array_positions(w.weights, 'A')) AS tf,
                       count(*) OVER (PARTITION BY w.lexeme) AS df
                FROM eligible e CROSS JOIN LATERAL unnest(e.vec) AS w
                WHERE w.lexeme = ANY(tsvector_to_array(to_tsvector('english', %s)))
            ), scores AS (
                SELECT id, sum(ln(1 + (n - df + 0.5) / (df + 0.5))
                       * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * token_count / avg_len))) AS rank
                FROM matches CROSS JOIN corpus GROUP BY id
            )
            SELECT c.id::text AS chunk_id, d.id::text AS document_id, c.heading, c.content,
                   d.source_url, d.source_path, scores.rank::float8 AS score,
                   json_build_object('audience', d.audience, 'region', d.region) AS classification
            FROM scores JOIN chunks c ON c.id = scores.id JOIN documents d ON d.id = c.document_id
            ORDER BY scores.rank DESC, d.source_path, c.ordinal LIMIT %s
            """,
            (audiences, regions, DEFAULT_TENANT, query, limit),
        )
        return cursor.fetchall()
