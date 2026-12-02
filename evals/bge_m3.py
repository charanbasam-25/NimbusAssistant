"""Index eligible passages locally and run exact, access-scoped cosine search."""

import json
import math
from urllib.request import Request, urlopen

import psycopg
from nimbus_api.access import PERSONA_ACCESS
from nimbus_api.config import database_url
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

MODEL = "bge-m3:567m"
URL = "http://127.0.0.1:11434/api/"


def model_spec():
    with urlopen(URL + "tags", timeout=10) as response:
        models = json.load(response)["models"]
    for model in models:
        if model["name"] == MODEL:
            return {"model": MODEL, "digest": model["digest"], "dimensions": 1024}
    raise RuntimeError(f"Install {MODEL} in local Ollama first")


def embed(inputs):
    body = {"model": MODEL, "input": inputs, "truncate": False}
    request = Request(
        URL + "embed", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urlopen(request, timeout=300) as response:
        vectors = json.load(response)["embeddings"]
    if len(vectors) != len(inputs) or any(
        len(v) != 1024 or not all(map(math.isfinite, v)) or not any(v) for v in vectors
    ):
        raise ValueError("Unexpected BGE-M3 embedding output")
    return vectors


def index_chunks(connection, spec):
    total = 0
    while True:
        with connection.transaction():
            rows = connection.execute(
                """SELECT id, embedding_input FROM chunks WHERE NOT flagged AND
                   (embedding IS NULL OR embedding_spec IS DISTINCT FROM %s)
                   ORDER BY id LIMIT 12 FOR UPDATE""",
                (Jsonb(spec),),
            ).fetchall()
            if not rows:
                return total
            vectors = embed([text for _, text in rows])
            with connection.cursor() as cursor:
                cursor.executemany(
                    "UPDATE chunks SET embedding = %s::vector, embedding_spec = %s WHERE id = %s",
                    [(str(v), Jsonb(spec), row[0]) for row, v in zip(rows, vectors, strict=True)],
                )
        total += len(rows)
        if total % 120 == 0:
            print(f"Indexed {total} passages", flush=True)


def search_vector(connection, question, limit, spec):
    audiences, regions = PERSONA_ACCESS[question["persona"]]
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """WITH visible AS MATERIALIZED (
                   SELECT d.source_path, d.source_url, d.audience, d.region,
                          c.id::text AS chunk_id, d.id::text AS document_id, c.heading,
                          c.ordinal, c.content, c.embedding, c.embedding_spec
                   FROM chunks c JOIN documents d ON d.id = c.document_id
                   WHERE NOT c.flagged AND d.audience = ANY(%s) AND d.region = ANY(%s)
               ) SELECT source_path, source_url, document_id, chunk_id, heading, content,
                    embedding <=> %s::vector AS distance,
                    json_build_object('audience', audience, 'region', region) AS classification,
                    bool_and(embedding IS NOT NULL AND embedding_spec IS NOT DISTINCT FROM %s)
                    OVER () AS ready
                 FROM visible ORDER BY distance, source_path, ordinal LIMIT %s""",
            (
                audiences,
                regions,
                str(embed([question["query"]])[0]),
                Jsonb(spec),
                limit,
            ),
        )
        rows = cursor.fetchall()
    if rows and not rows[0]["ready"]:
        raise RuntimeError("Index the visible corpus with the current BGE-M3 model first")
    for row in rows:
        row["score"] = 1.0 - row["distance"]
    return rows


if __name__ == "__main__":
    with psycopg.connect(database_url(), autocommit=True) as db:
        print(f"Indexed {index_chunks(db, model_spec())} new or changed passages")
