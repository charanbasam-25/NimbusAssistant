"""PostgreSQL full-text search used as Nimbus's first retrieval baseline."""

import os
from typing import Any, Literal

import psycopg

from nimbus_api import tracing
from nimbus_api import bm25_postings
from nimbus_api.access import DEFAULT_TENANT, PERSONA_ACCESS, Persona

QueryMode = Literal["and", "or"]


@tracing.search("keyword")
def search_chunks(
    connection: psycopg.Connection[Any],
    query: str,
    persona: Persona,
    limit: int = 5,
    query_mode: QueryMode = "and",
    *,
    tenant_id: str = DEFAULT_TENANT,
) -> list[dict[str, Any]]:
    """Find matching passages and return them with their source details.

    ``and`` preserves the production baseline. ``or`` is an experiment that
    allows any surviving query term to match, for recall comparisons.
    """
    # Reject blank/tiny searches and unreasonable result counts before querying Postgres.
    normalized_query = query.strip()
    if len(normalized_query) < 3:
        raise ValueError("query must contain at least 3 non-whitespace characters")
    if not 1 <= limit <= 20:
        raise ValueError("limit must be between 1 and 20")
    if query_mode not in {"and", "or"}:
        raise ValueError("query_mode must be 'and' or 'or'")

    audiences, regions = PERSONA_ACCESS[persona]
    if query_mode == "and":
        query_builder = "SELECT plainto_tsquery('english', %s) AS query"
    else:
        # Normalize each word separately, then OR the safe tsquery fragments.
        # Constructing the expression in SQL avoids interpolating user text as
        # tsquery syntax while letting evaluation compare broader matching.
        query_builder = """
            SELECT string_agg('(' || term_query::text || ')', ' | ')::tsquery AS query
            FROM (
                SELECT plainto_tsquery('english', term) AS term_query
                FROM regexp_split_to_table(%s, '[[:space:]]+') AS words(term)
            ) AS terms
            WHERE numnode(term_query) > 0
        """
    rows = connection.execute(
        f"""
        -- Join each passage to its source document so the result can be cited/inspected.
        SELECT c.id, c.ordinal, c.heading, c.content, d.id, d.source_path,
               d.source_url, d.title, d.source_commit, c.embedding_input,
               c.content_hash, c.embedding_spec, c.processing, d.audience, d.region,
               -- PostgreSQL gives each match a ranking score; higher ranks come first.
               ts_rank_cd(c.search_text, q.query) AS score
        FROM chunks AS c
        JOIN documents AS d ON d.id = c.document_id AND d.tenant_id = c.tenant_id
        -- Turn plain user text into terms PostgreSQL's English full-text search understands.
        CROSS JOIN ({query_builder}) AS q
        WHERE c.search_text @@ q.query
          AND NOT c.flagged
          -- Apply the audience and region restrictions inside the search itself.
          AND d.audience = ANY(%s::text[])
          AND d.region = ANY(%s::text[])
          AND d.tenant_id = %s
        -- Stable tie-breakers make equally ranked results easier to reproduce.
        ORDER BY score DESC, d.source_path ASC, c.ordinal ASC
        LIMIT %s
        """,
        (normalized_query, audiences, regions, tenant_id, limit),
    ).fetchall()

    # Convert database rows into named fields, which are easier for FastAPI/UI clients to use.
    return [
        {
            "chunk_id": str(row[0]),
            "ordinal": row[1],
            "heading": row[2],
            "content": row[3],
            "document_id": str(row[4]),
            "source_path": row[5],
            "source_url": row[6],
            "title": row[7],
            "source_commit": row[8],
            "source_id": row[5],
            "source_rev": row[8],
            "record_id": f"{row[5]}@{row[8]}/{row[1]}",
            "embedding_input": row[9],
            "content_hash": row[10],
            "embedding_spec": row[11],
            "processing": row[12],
            "classification": {"audience": row[13], "region": row[14]},
            "score": float(row[15]),
        }
        for row in rows
    ]


def top_k_documents(passages: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
    """Keep each page's best-ranked passage, then return the first k pages."""
    seen_paths: set[str] = set()
    documents: list[dict[str, Any]] = []
    for passage in passages:
        source_path = passage["source_path"]
        if source_path not in seen_paths:
            seen_paths.add(source_path)
            documents.append(passage)
            if len(documents) == k:
                break
    return documents


@tracing.search("bm25")
def search_bm25(
    connection, query, persona, limit=20, *, tenant_id=DEFAULT_TENANT, prefer_postings=False
):
    """Rank indexed matches using statistics from the same visible corpus."""
    if tenant_id == bm25_postings.TENANT and (
        prefer_postings or os.getenv("WIX_BM25_POSTINGS_ENABLED") == "1"
    ):
        hits = bm25_postings.lookup(connection, query, persona, limit)
        if hits is not None:
            return hits

    from psycopg.rows import dict_row

    audiences, regions = PERSONA_ACCESS[persona]
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            WITH terms AS MATERIALIZED (
                SELECT lexemes, (
                    SELECT string_agg(quote_literal(term), ' | ')::tsquery
                    FROM unnest(lexemes) AS term
                ) AS query
                FROM (SELECT tsvector_to_array(to_tsvector('english', %s)) AS lexemes) parsed
            ), scope AS MATERIALIZED (
                SELECT id, tenant_id FROM documents
                WHERE tenant_id = %s AND audience = ANY(%s) AND region = ANY(%s)
            ), corpus AS (
                SELECT count(*) AS n, avg(token_count) AS avg_len
                FROM chunks c JOIN scope d ON c.document_id = d.id AND c.tenant_id = d.tenant_id
                WHERE NOT c.flagged AND (SELECT query IS NOT NULL FROM terms)
            ), matches AS (
                SELECT c.id, c.token_count, w.lexeme,
                       cardinality(w.positions) + cardinality(array_positions(w.weights, 'A')) AS tf,
                       count(*) OVER (PARTITION BY w.lexeme) AS df
                FROM chunks c JOIN scope d ON c.document_id = d.id AND c.tenant_id = d.tenant_id
                CROSS JOIN LATERAL unnest(c.bm25_text) AS w
                WHERE NOT c.flagged AND c.bm25_text @@ (SELECT query FROM terms)
                  AND w.lexeme = ANY(ARRAY(SELECT unnest(lexemes) FROM terms))
            ), scores AS (
                SELECT id, sum(ln(1 + (n - df + 0.5) / (df + 0.5))
                       * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * token_count / avg_len))) AS rank
                FROM matches CROSS JOIN corpus GROUP BY id
            )
            SELECT c.id::text AS chunk_id, d.id::text AS document_id, c.ordinal, c.heading,
                   c.content, d.source_url, d.source_path, d.title, d.source_commit,
                   c.embedding_input, c.content_hash, c.embedding_spec, c.processing,
                   scores.rank::float8 AS score,
                   json_build_object('audience', d.audience, 'region', d.region) AS classification
            FROM scores JOIN chunks c ON c.id = scores.id
            JOIN documents d ON d.id = c.document_id AND d.tenant_id = c.tenant_id
            ORDER BY scores.rank DESC, d.source_path, c.ordinal, c.id LIMIT %s
            """,
            (query, tenant_id, audiences, regions, limit),
        )
        return cursor.fetchall()


RETRIEVAL_FIELDS = (
    "chunk_id",
    "document_id",
    "ordinal",
    "heading",
    "content",
    "source_path",
    "source_url",
    "title",
    "source_commit",
    "source_id",
    "source_rev",
    "record_id",
    "embedding_input",
    "content_hash",
    "embedding_spec",
    "processing",
    "classification",
    "score",
    "distance",
    "ready",
)


def retrieval_hit(passage):
    """Give all API rankers the same fields, including optional dense diagnostics."""
    hit = {field: passage.get(field) for field in RETRIEVAL_FIELDS}
    path, revision, ordinal = hit["source_path"], hit["source_commit"], hit["ordinal"]
    hit["source_id"] = path
    hit["source_rev"] = revision
    hit["record_id"] = f"{path}@{revision}/{ordinal}" if revision is not None else None
    return hit
