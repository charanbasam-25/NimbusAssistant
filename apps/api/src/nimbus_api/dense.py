"""Index eligible passages locally and run exact, access-scoped cosine search."""

import json
import math
from urllib.error import URLError
from urllib.request import Request, urlopen

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from nimbus_api import tracing
from nimbus_api.access import DEFAULT_TENANT, PERSONA_ACCESS
from nimbus_api.config import AnswerSelection
from nimbus_api.retrieval import top_k_documents

MODEL = "bge-m3:567m"
URL = "http://127.0.0.1:11434/api/"


class DenseUnavailable(RuntimeError):
    """The embedding service or the visible index is not ready for search."""


def read_ollama(request, timeout):
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
            if not isinstance(payload, dict):
                raise DenseUnavailable("Expected an Ollama response object")
            return payload
    except (URLError, TimeoutError, ValueError, OSError) as error:
        raise DenseUnavailable("Ollama embedding service unavailable") from error


def model_spec(timeout=10):
    models = read_ollama(URL + "tags", timeout).get("models", [])
    if not isinstance(models, list):
        raise DenseUnavailable("Invalid Ollama model inventory")
    for model in models:
        if isinstance(model, dict) and model.get("name") == MODEL and model.get("digest"):
            return {"model": MODEL, "digest": model["digest"], "dimensions": 1024}
    raise DenseUnavailable(f"Install {MODEL} in local Ollama first")


def embed(inputs):
    body = {"model": MODEL, "input": inputs, "truncate": False}
    request = Request(
        URL + "embed", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    vectors = read_ollama(request, 300).get("embeddings", [])
    if (
        not isinstance(vectors, list)
        or len(vectors) != len(inputs)
        or any(
            not isinstance(v, list)
            or len(v) != 1024
            or not all(isinstance(x, (float, int)) and math.isfinite(x) for x in v)
            or not any(v)
            for v in vectors
        )
    ):
        raise DenseUnavailable("Unexpected BGE-M3 embedding output")
    return vectors


@tracing.search("dense")
def search_vector(connection, question, limit, spec, *, query_vector=None, article_type=None):
    audiences, regions = PERSONA_ACCESS[question["persona"]]
    if query_vector is None:
        query_vector = embed([question["query"]])[0]
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """WITH visible AS MATERIALIZED (
                   SELECT d.source_path, d.source_url, d.audience, d.region,
                          c.id::text AS chunk_id, d.id::text AS document_id, c.heading,
                          c.ordinal, c.content, c.embedding, c.embedding_spec, d.title, d.source_commit,
                          c.embedding_input, c.content_hash, c.processing
                   FROM chunks c JOIN documents d ON d.id = c.document_id AND d.tenant_id = c.tenant_id
                   WHERE NOT c.flagged AND d.audience = ANY(%s) AND d.region = ANY(%s)
                     AND d.tenant_id = %s
                     AND (%s::text IS NULL OR d.metadata->>'article_type' = %s)
               ) SELECT source_path, source_url, document_id, chunk_id, heading, content,
                    ordinal, title, source_commit, embedding_input, content_hash, embedding_spec,
                    processing,
                    embedding <=> %s::vector AS distance,
                    json_build_object('audience', audience, 'region', region) AS classification,
                    bool_and(embedding IS NOT NULL AND embedding_spec IS NOT DISTINCT FROM %s)
                    OVER () AS ready
                 FROM visible ORDER BY distance, source_path, ordinal LIMIT %s""",
            (
                audiences,
                regions,
                question.get("tenant_id", DEFAULT_TENANT),
                article_type,
                article_type,
                str(query_vector),
                Jsonb(spec),
                limit,
            ),
        )
        rows = cursor.fetchall()
    if rows and not rows[0]["ready"]:
        raise DenseUnavailable("Index the visible corpus with the current BGE-M3 model first")
    for row in rows:
        row["score"] = 1.0 - row["distance"]
    return rows


CANDIDATE_LIMIT = 20
ANSWER_PAGES = 5
ANSWER_SIBLING_CANDIDATES = 8


def search_known_issues(connection, query, persona, tenant_id, *, spec=None, query_vector=None):
    """Rank all visible issue chunks before keeping each article's best match."""
    hits = search_vector(
        connection,
        {"query": query, "persona": persona, "tenant_id": tenant_id},
        None,
        spec or model_spec(),
        query_vector=query_vector,
        article_type="known_issue",
    )
    return top_k_documents(hits, 2)


def dense_candidates(
    connection, query, persona, tenant_id=DEFAULT_TENANT, *, limit=CANDIDATE_LIMIT
):
    return search_vector(
        connection,
        {"query": query, "persona": persona, "tenant_id": tenant_id},
        limit,
        model_spec(),
    )


def search_dense_pages(connection, query, persona, limit=ANSWER_PAGES, *, tenant_id=DEFAULT_TENANT):
    """Return the highest-ranked passage from each selected page for search clients."""
    return top_k_documents(dense_candidates(connection, query, persona, tenant_id), limit)


def select_answer_evidence(hits, top_k=ANSWER_PAGES, *, selection: AnswerSelection = "5+siblings"):
    """Choose the primary pages and how to use the two additional passage slots."""
    if selection == "7-distinct":
        return top_k_documents(hits, top_k + 2)
    primary = top_k_documents(hits, top_k)
    seen = {hit["chunk_id"] for hit in primary}
    pages = {hit["source_path"] for hit in primary}
    siblings = []
    early_pages = set()
    for hit in hits[:top_k]:
        page = hit["source_path"]
        if hit["chunk_id"] in seen or page not in pages or page in early_pages:
            continue
        siblings.append(hit)
        seen.add(hit["chunk_id"])
        early_pages.add(page)
        if len(siblings) == 2:
            return primary + siblings

    used_sections = {(hit["source_path"], hit.get("heading")) for hit in primary + siblings}
    for hit in hits[:ANSWER_SIBLING_CANDIDATES]:
        page = hit["source_path"]
        if page not in pages or (page, hit.get("heading")) in used_sections:
            continue
        body = hit.get("content", "").lstrip()
        if body and not body.startswith(("```", "~~~", "[Example source:")):
            used_sections.add((page, hit.get("heading")))
            siblings.append(hit)
            if len(siblings) == 2:
                break
    return primary + siblings


@tracing.search("dense", "top_k")
def search_answer_evidence(
    connection,
    query,
    persona,
    *,
    tenant_id=DEFAULT_TENANT,
    top_k=ANSWER_PAGES,
    selection: AnswerSelection = "5+siblings",
):
    return select_answer_evidence(
        dense_candidates(connection, query, persona, tenant_id), top_k, selection=selection
    )
