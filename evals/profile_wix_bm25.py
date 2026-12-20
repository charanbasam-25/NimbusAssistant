"""Benchmark score-preserving BM25 variants in one private Wix snapshot."""

import argparse
import json
import math
import random
from pathlib import Path
from time import perf_counter

import psycopg
from nimbus_api.config import database_url
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import search_bm25
from psycopg.rows import dict_row
from run_retrieval_v2 import ROOT, load_cases, wix_coverage

POSTINGS_SQL = """
CREATE TEMP TABLE wix_eval_postings AS
SELECT c.id AS chunk_id, c.token_count, w.lexeme,
       cardinality(w.positions) + cardinality(array_positions(w.weights, 'A')) AS tf
FROM chunks c JOIN documents d
  ON c.document_id = d.id AND c.tenant_id = d.tenant_id
CROSS JOIN LATERAL unnest(c.bm25_text) AS w
WHERE d.tenant_id = 'wix' AND d.audience = 'public' AND d.region = 'global' AND NOT c.flagged
"""
STATS_SQL = """
CREATE TEMP TABLE wix_eval_corpus AS
SELECT count(*) AS n, avg(c.token_count) AS avg_len
FROM chunks c JOIN documents d
  ON c.document_id = d.id AND c.tenant_id = d.tenant_id
WHERE d.tenant_id = 'wix' AND d.audience = 'public' AND d.region = 'global' AND NOT c.flagged
"""
SCORED_SQL = """
CREATE TEMP TABLE wix_eval_scored AS
WITH frequency AS (
    SELECT chunk_id, lexeme, tf, token_count, count(*) OVER (PARTITION BY lexeme) AS df
    FROM wix_eval_postings
)
SELECT chunk_id, lexeme, ln(1 + (n - df + 0.5) / (df + 0.5))
       * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * token_count / avg_len)) AS contribution
FROM frequency CROSS JOIN wix_eval_corpus
"""
MATCHED_SQL = """
SELECT scores.id::text AS chunk_id, d.source_path, scores.score::float8 AS score FROM (
    SELECT chunk_id AS id, sum(contribution ORDER BY lexeme) AS score
    FROM wix_eval_scored
    WHERE lexeme = ANY(tsvector_to_array(to_tsvector('english', %s)))
    GROUP BY chunk_id
) scores JOIN chunks c ON c.id = scores.id
JOIN documents d ON c.document_id = d.id AND c.tenant_id = d.tenant_id
WHERE d.tenant_id = 'wix' AND d.audience = 'public' AND d.region = 'global' AND NOT c.flagged
ORDER BY score DESC, d.source_path, c.ordinal, c.id LIMIT %s
"""
DYNAMIC_SQL = """
WITH frequency AS (
    SELECT chunk_id, lexeme, tf, token_count, count(*) OVER (PARTITION BY lexeme) AS df
    FROM wix_eval_postings
    WHERE lexeme = ANY(tsvector_to_array(to_tsvector('english', %s)))
), scores AS (
    SELECT chunk_id,
           sum(ln(1 + (n - df + 0.5) / (df + 0.5))
               * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * token_count / avg_len))
               ORDER BY lexeme) AS score
    FROM frequency CROSS JOIN wix_eval_corpus
    GROUP BY chunk_id
)
SELECT scores.chunk_id::text, scores.score::float8
FROM scores JOIN chunks c ON c.id = scores.chunk_id
JOIN documents d ON c.document_id = d.id AND c.tenant_id = d.tenant_id
WHERE d.tenant_id = 'wix' AND d.audience = 'public' AND d.region = 'global' AND NOT c.flagged
ORDER BY score DESC, d.source_path, c.ordinal, c.id LIMIT %s
"""


def stage(db):
    sizes = {}
    for statements, relation in (
        ((STATS_SQL, POSTINGS_SQL), "wix_eval_postings"),
        ((SCORED_SQL,), "wix_eval_scored"),
    ):
        started = perf_counter()
        for stmt in statements:
            db.execute(stmt)
        db.execute(f"CREATE INDEX ON {relation} (lexeme)")
        db.execute(f"ANALYZE {relation}")
        rows, storage = db.execute(
            f"SELECT count(*), pg_total_relation_size(%s) FROM {relation}", (relation,)
        ).fetchone()
        sizes[relation] = {
            "build_ms": (perf_counter() - started) * 1000,
            "rows": rows,
            "bytes": storage,
        }
    return sizes


def precomputed_candidates(db, query, depth):
    with db.cursor(row_factory=dict_row) as cursor:
        cursor.execute(MATCHED_SQL, (query, depth))
        return cursor.fetchall()


def measure(db, query, strategy, depth=40):
    start = perf_counter()
    if strategy == "current":
        pairs = [
            (hit["chunk_id"], hit["score"])
            for hit in search_bm25(db, query, "guest", depth, tenant_id="wix")
        ]
    elif strategy == "postings":
        pairs = db.execute(DYNAMIC_SQL, (query, depth)).fetchall()
    else:
        pairs = [
            (hit["chunk_id"], hit["score"])
            for hit in precomputed_candidates(db, query, depth)
        ]
    return (perf_counter() - start) * 1000, pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    _, _, _, entry, cases = load_cases(ROOT, "simulated")
    cases = random.Random(19).sample(cases, 48)
    rows = []
    strategies = ("current", "postings", "precomputed")
    with psycopg.connect(database_url()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        wix_coverage(
            db,
            entry["revision"],
            entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
        )
        sizes = stage(db)
        for strategy in strategies:
            measure(db, mask_pii(cases[0].question).text, strategy)
        for i, case in enumerate(cases):
            query = mask_pii(case.question).text
            order = strategies[i % 3 :] + strategies[: i % 3]
            results = {name: measure(db, query, name) for name in order}
            baseline = results["current"][1]
            row = {"question_id": case.row_id, "current_ms": results["current"][0]}
            for name in ("postings", "precomputed"):
                latency, hits = results[name]
                if [id_ for id_, _ in hits] != [id_ for id_, _ in baseline]:
                    raise ValueError(f"{name} rank mismatch on {case.row_id}")
                delta = max(
                    (abs(a[1] - b[1]) for a, b in zip(hits, baseline, strict=True)),
                    default=0,
                )
                if not math.isclose(delta, 0, abs_tol=1e-10):
                    raise ValueError(f"{name} score mismatch on {case.row_id}")
                row[f"{name}_ms"] = latency
                row[f"{name}_max_score_delta"] = delta
            rows.append(row)
        db.rollback()
    (args.output_dir / "lexical-cases.jsonl").write_text(
        "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )
    (args.output_dir / "lexical-snapshot.json").write_text(
        json.dumps(
            {"wix_revision": entry["revision"], "temporary_tables": sizes}, indent=2
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        f"Verified complete top-40 chunk rank and score parity on {len(rows)} cases",
        flush=True,
    )


if __name__ == "__main__":
    main()
