"""PostgreSQL full-text search used as Nimbus's first retrieval baseline."""

from typing import Any, Literal

import psycopg

from nimbus_api.access import DEFAULT_TENANT, PERSONA_ACCESS, Persona

QueryMode = Literal["and", "or"]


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
