"""Index eligible passages with the embedding model used by the API."""

import psycopg
from nimbus_api.access import DEFAULT_TENANT
from nimbus_api.config import database_url
from nimbus_api.dense import embed, model_spec
from psycopg.types.json import Jsonb


def index_chunks(connection, spec, tenant_id=DEFAULT_TENANT):
    total = 0
    while True:
        with connection.transaction():
            rows = connection.execute(
                """SELECT id, embedding_input FROM chunks WHERE tenant_id = %s AND NOT flagged AND
                   (embedding IS NULL OR embedding_spec IS DISTINCT FROM %s)
                   ORDER BY id LIMIT 12 FOR UPDATE""",
                (tenant_id, Jsonb(spec)),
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


if __name__ == "__main__":
    with psycopg.connect(database_url(), autocommit=True) as db:
        print(f"Indexed {index_chunks(db, model_spec())} new or changed passages")
