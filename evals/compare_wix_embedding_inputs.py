"""Compare Wix document embedding inputs on a shared temporary corpus."""

import argparse
import json
import random
import sqlite3
from contextlib import closing
from pathlib import Path
from time import perf_counter

import psycopg
from compare_wix_selection import sql_search
from ingest_wixqa import EmbeddingCache
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.dense import embed, model_spec
from nimbus_api.hybrid import weighted_rrf
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import search_bm25, top_k_documents
from psycopg.conninfo import make_conninfo
from run_retrieval_v2 import ROOT, WIX, load_cases, wix_coverage
from sweep_wix_hybrid import score, summarize

SEED = 19
SAMPLE_SIZE = 40
NEGATIVES_PER_RANKER = 4
BASELINE = "title-heading-body"
VARIANT = "heading-body"


def alternative_input(title, heading, body):
    """Drop the document title, including a repeated copy in the chunk heading."""
    if heading and heading.strip().casefold() != title.strip().casefold():
        return f"{heading.strip()}: {body}"
    return body


def pooled_ids(case, dense, bm25):
    return set(case.gold_ids) | {
        hit["source_path"]
        for rank in (dense, bm25)
        for hit in top_k_documents(rank, NEGATIVES_PER_RANKER)
    }


def prepare(db, cohorts, spec, depth, all_ids):
    ids = set()
    prepared = {}
    for cohort, cases in cohorts.items():
        for case in cases:
            query = mask_pii(case.question).text
            started = perf_counter()
            vector = embed([query])[0]
            embedding_ms = (perf_counter() - started) * 1000
            dense, _ = sql_search(db, query, vector, spec, depth)
            bm25 = search_bm25(db, query, "guest", depth, tenant_id="wix")
            ids.update(pooled_ids(case, dense, bm25))
            prepared[case.row_id] = (query, vector, embedding_ms)
        print(f"Prepared {len(cases)} {cohort} questions", flush=True)
    if ids - all_ids:
        raise ValueError("Pool contains an article outside the pinned Wix corpus")
    return ids, prepared


def stage(db, ids, revision):
    """Copy only scoped documents and eligible chunks, with no serving writes."""
    db.execute(
        """
        CREATE TEMP TABLE documents AS
        SELECT * FROM public.documents
        WHERE tenant_id = 'wix' AND audience = 'public' AND region = 'global'
          AND source_commit = %s AND source_path = ANY(%s)
        """,
        (revision, sorted(ids)),
    )
    db.execute("""
        CREATE TEMP TABLE chunks AS
        SELECT c.* FROM public.chunks c
        JOIN pg_temp.documents d ON d.id = c.document_id AND d.tenant_id = c.tenant_id
        WHERE NOT c.flagged
    """)
    db.execute("""
        CREATE UNIQUE INDEX ON pg_temp.chunks (id);
        ANALYZE pg_temp.documents;
        ANALYZE pg_temp.chunks
    """)
    count = db.execute("SELECT count(*) FROM pg_temp.documents").fetchone()[0]
    if count != len(ids):
        raise ValueError("Temporary corpus does not match selected article IDs")
    return db.execute("""
        SELECT c.id, d.title, c.heading, c.content, c.embedding_input
        FROM pg_temp.chunks c JOIN pg_temp.documents d ON d.id = c.document_id
        ORDER BY d.source_path, c.ordinal, c.id
    """).fetchall()


def stage_alternative(db, chunks, cache, spec):
    cache_spec = {**spec, "input_profile": VARIANT}
    changed = [
        (id_, text)
        for id_, title, heading, content, original in chunks
        if (text := alternative_input(title, heading, content)) != original
    ]
    calls = 0
    for offset in range(0, len(changed), 24):
        batch = changed[offset : offset + 24]
        vectors, fresh = cache.get_vectors(cache_spec, [text for _, text in batch])
        calls += fresh
        with db.cursor() as cursor:
            cursor.executemany(
                "UPDATE pg_temp.chunks SET embedding = %s::vector, embedding_input = %s WHERE id = %s",
                [
                    (vector, text, id_)
                    for (id_, text), vector in zip(batch, vectors, strict=True)
                ],
            )
        done = offset + len(batch)
        if done % 120 == 0 or done == len(changed):
            print(
                f"Embedded or restored {done}/{len(changed)} alternate passages",
                flush=True,
            )
    return {"changed_passages": len(changed), "new_model_inputs": calls}


def retrieve(db, cohorts, prepared, spec, config, profile, lexical_cache):
    depth = config.hybrid_candidate_depth
    rows = {cohort: [] for cohort in cohorts}
    for cohort, cases in cohorts.items():
        for case in cases:
            query, vector, embedding_ms = prepared[case.row_id]
            hits, dense_ms = sql_search(db, query, vector, spec, depth)
            if case.row_id not in lexical_cache:
                started = perf_counter()
                sparse = search_bm25(db, query, "guest", depth, tenant_id="wix")
                lexical_cache[case.row_id] = sparse, (perf_counter() - started) * 1000
            sparse, bm25_ms = lexical_cache[case.row_id]
            started = perf_counter()
            fused = weighted_rrf(hits, sparse, config.weights)
            fusion_ms = (perf_counter() - started) * 1000
            rows[cohort].extend(
                (
                    score(case, hits, f"dense/{profile}", embedding_ms + dense_ms),
                    score(
                        case,
                        fused,
                        f"hybrid/{profile}",
                        embedding_ms + dense_ms + bm25_ms + fusion_ms,
                    ),
                )
            )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "data/processed/wix-input-pilot"
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    spec = model_spec()
    config = load_tenant_config("wix").retrieval
    _, _, _, entry, synthetic = load_cases(ROOT, "synthetic")
    _, _, _, sim_entry, simulated = load_cases(ROOT, "simulated")
    if sim_entry["revision"] != entry["revision"]:
        raise ValueError("Wix cohort revisions do not match")
    cohorts = {
        "development": random.Random(SEED).sample(synthetic, SAMPLE_SIZE),
        "simulated": random.Random(SEED).sample(simulated, SAMPLE_SIZE),
    }
    with (
        psycopg.connect(
            make_conninfo(database_url(), options="-c search_path=pg_temp,public")
        ) as db,
        closing(sqlite3.connect(args.output_dir / "variant-cache.sqlite3")) as local,
    ):
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        corpus_ids, searchable = wix_coverage(
            db,
            entry["revision"],
            entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
        )
        ids, prepared = prepare(
            db, cohorts, spec, config.hybrid_candidate_depth, corpus_ids
        )
        chunks = stage(db, ids, entry["revision"])
        print(
            f"Temporary Wix pool: {len(ids)} articles, {len(chunks)} passages",
            flush=True,
        )
        lexical_cache = {}
        baseline = retrieve(
            db, cohorts, prepared, spec, config, BASELINE, lexical_cache
        )
        cache = EmbeddingCache(local)
        changed = stage_alternative(db, chunks, cache, spec)
        alternate = retrieve(
            db, cohorts, prepared, spec, config, VARIANT, lexical_cache
        )
        repeated = stage_alternative(db, chunks, cache, spec)
    if repeated["new_model_inputs"] or model_spec() != spec:
        raise ValueError("Cache replay or pinned model verification failed")

    report = {
        "dataset": WIX,
        "revision": entry["revision"],
        "embedding_model": spec,
        "seed": SEED,
        "pool_articles": len(ids),
        "pool_passages": len(chunks),
        "pool_policy": "gold union plus first four unique articles from each full-corpus ranker",
        "seed_ranker_depth": config.hybrid_candidate_depth,
        "search_depth": config.hybrid_candidate_depth,
        "hybrid_weights": config.weights.model_dump(),
        "variant_index": changed,
        "repeat_model_inputs": repeated["new_model_inputs"],
        "sets": {},
    }
    for cohort, cases in cohorts.items():
        rows = baseline[cohort] + alternate[cohort]
        report["sets"][cohort] = {
            f"{mode}/{profile}": summarize(
                [row for row in rows if row["config"] == f"{mode}/{profile}"]
            )
            for mode in ("dense", "hybrid")
            for profile in (BASELINE, VARIANT)
        }
        report["sets"][cohort]["unsearchable_gold_questions"] = sum(
            bool(set(case.gold_ids) - searchable) for case in cases
        )
        (args.output_dir / f"{cohort}.jsonl").write_text(
            "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows),
            encoding="utf-8",
        )
    (args.output_dir / "summary.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
