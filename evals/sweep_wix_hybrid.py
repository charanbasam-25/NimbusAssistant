"""Select a weighted RRF configuration on Wix development and verify it once."""

import argparse
import json
import random
from pathlib import Path
from statistics import fmean
from time import perf_counter

import psycopg
from compare_wix_selection import percentile, sql_search
from nimbus_api.config import RetrievalWeights, database_url
from nimbus_api.dense import embed, model_spec
from nimbus_api.hybrid import RRF_CONSTANT, weighted_rrf
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import search_bm25, top_k_documents
from run_retrieval_v2 import ROOT, WIX, load_cases, wix_coverage

SEED = 19
DEPTHS = (20, 40)
WEIGHTS = (5, 6, 7, 8, 9)
BASELINE = "dense-20"


def configurations():
    return {
        **{f"dense-{depth}": (depth, None) for depth in DEPTHS},
        **{
            f"hybrid-{depth}-{weight / 10:.1f}": (
                depth,
                RetrievalWeights(dense=weight / 10, bm25=(10 - weight) / 10),
            )
            for depth in DEPTHS
            for weight in WEIGHTS
        },
    }


def score(case, ranked, config, latency_ms):
    ids = [hit["source_path"] for hit in top_k_documents(ranked, 20)]
    gold = set(case.gold_ids)
    return {
        "id": case.row_id,
        "config": config,
        "gold_ids": case.gold_ids,
        "ranked_ids": ids,
        "recall_at_5": len(gold & set(ids[:5])) / len(gold),
        "recall_at_20": len(gold & set(ids)) / len(gold),
        "latency_ms": latency_ms,
    }


def summarize(rows):
    return {
        "questions": len(rows),
        "recall_at_5": fmean(row["recall_at_5"] for row in rows),
        "recall_at_20": fmean(row["recall_at_20"] for row in rows),
        "p50_ms": percentile([row["latency_ms"] for row in rows], 0.5),
        "p95_ms": percentile([row["latency_ms"] for row in rows], 0.95),
    }


def select_hybrid(stats, configs):
    def priority(name):
        depth, weights = configs[name]
        row = stats[name]
        return (row["recall_at_5"], row["recall_at_20"], -depth, weights.dense)

    return max((name for name, (_, weight) in configs.items() if weight), key=priority)


def promote(baseline, challenger):
    return (
        challenger["recall_at_5"] > baseline["recall_at_5"]
        and challenger["recall_at_20"] >= baseline["recall_at_20"]
    )


def evaluate(db, cases, configs, spec, corpus_ids):
    rows = {name: [] for name in configs}
    depths = sorted({depth for depth, _ in configs.values()})
    lexical_depths = {depth for depth, weights in configs.values() if weights}
    for index, case in enumerate(cases):
        if set(case.gold_ids) - corpus_ids:
            raise ValueError("Gold article is absent from the pinned Wix corpus")
        query = mask_pii(case.question).text
        started = perf_counter()
        vector = embed([query])[0]
        embedding_ms = (perf_counter() - started) * 1000
        queries = {}
        for depth in depths if index % 2 == 0 else depths[::-1]:
            dense, dense_ms = sql_search(db, query, vector, spec, depth)
            sparse, sparse_ms = [], 0
            if depth in lexical_depths:
                started = perf_counter()
                sparse = search_bm25(db, query, "guest", depth, tenant_id="wix")
                sparse_ms = (perf_counter() - started) * 1000
            if any(hit["source_path"] not in corpus_ids for hit in (*dense, *sparse)):
                raise ValueError("Retrieved an article outside the pinned Wix corpus")
            queries[depth] = (dense, dense_ms, sparse, sparse_ms)
        for name, (depth, weights) in configs.items():
            dense, dense_ms, sparse, sparse_ms = queries[depth]
            started = perf_counter()
            ranked = weighted_rrf(dense, sparse, weights) if weights else dense
            row = score(
                case,
                ranked,
                name,
                embedding_ms + dense_ms + (sparse_ms if weights else 0),
            )
            row["latency_ms"] += (perf_counter() - started) * 1000
            rows[name].append(row)
        if (index + 1) % 50 == 0:
            print(f"Scored {index + 1}/{len(cases)} questions", flush=True)
    return rows, {name: summarize(data) for name, data in rows.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "data/processed/wix-hybrid-sweep"
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    configs = configurations()
    spec = model_spec()
    _, _, _, entry, synthetic = load_cases(ROOT, "synthetic")
    _, _, _, sim_entry, simulated = load_cases(ROOT, "simulated")
    if sim_entry["revision"] != entry["revision"]:
        raise ValueError("Wix cohort revisions do not match")
    dev = random.Random(SEED).sample(synthetic, 200)
    with psycopg.connect(database_url()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        corpus_ids, _ = wix_coverage(
            db,
            entry["revision"],
            entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
        )
        print("Synthetic development sweep", flush=True)
        dev_rows, dev_stats = evaluate(db, dev, configs, spec, corpus_ids)
        winner = select_hybrid(dev_stats, configs)
        print(f"Simulated verification of {winner} against dense", flush=True)
        sim_configs = {name: configs[name] for name in (BASELINE, "dense-40", winner)}
        sim_rows, sim_stats = evaluate(db, simulated, sim_configs, spec, corpus_ids)
    if model_spec() != spec:
        raise ValueError("Embedding model changed during sweep")
    report = {
        "dataset": WIX,
        "revision": entry["revision"],
        "embedding": spec,
        "seed": SEED,
        "rrf_constant": RRF_CONSTANT,
        "development_winner": winner,
        "promote_hybrid": promote(sim_stats[BASELINE], sim_stats[winner]),
        "development": dev_stats,
        "simulated": sim_stats,
    }
    for name, sets in (("development", dev_rows), ("simulated", sim_rows)):
        (args.output_dir / f"{name}.jsonl").write_text(
            "".join(
                json.dumps(row, separators=(",", ":")) + "\n"
                for rows in sets.values()
                for row in rows
            ),
            encoding="utf-8",
        )
    (args.output_dir / "summary.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
