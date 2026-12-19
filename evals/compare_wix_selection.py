"""Compare Wix answer evidence selection and exact dense search depth."""

import argparse
import json
import math
import random
from pathlib import Path
from statistics import fmean
from time import perf_counter

import psycopg
from nimbus_api.config import database_url
from nimbus_api.dense import embed, model_spec, search_vector, select_answer_evidence
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import top_k_documents
from run_retrieval_v2 import ROOT, WIX, load_cases, score, wix_coverage

BASE = "5+siblings"
SELECTORS = (BASE, "6+1", "7-distinct")
COHORTS = ("synthetic", "simulated", "expert")
BASE_DEPTH = 20
DEEP_DEPTH = 40


def choose_passages(hits, selector):
    if selector == BASE:
        return select_answer_evidence(hits)
    if selector == "6+1":
        return select_answer_evidence(hits, top_k=6)[:7]
    if selector == "7-distinct":
        return top_k_documents(hits, 7)
    raise ValueError(f"Unknown selector {selector!r}")


def percentile(values, fraction):
    return sorted(values)[math.ceil(len(values) * fraction) - 1]


def measure_case(case, hits, selector, depth, embedding_ms, search_ms):
    started = perf_counter()
    selected = choose_passages(hits, selector)
    selection_ms = (perf_counter() - started) * 1000
    ranked = list(dict.fromkeys(hit["source_path"] for hit in hits))
    selected_ids = list(dict.fromkeys(hit["source_path"] for hit in selected))
    gold = set(case.gold_ids)
    return {
        "id": case.row_id,
        "selector": selector,
        "depth": depth,
        "gold_ids": case.gold_ids,
        "ranked_ids": ranked,
        "selected_ids": selected_ids,
        "selected_passages": len(selected),
        "recall_at_5": score(ranked, gold)["recall_at_5"],
        "candidate_any_gold": bool(gold.intersection(ranked)),
        "context_any_gold": bool(gold.intersection(selected_ids)),
        "context_recall": len(gold.intersection(selected_ids)) / len(gold),
        "search_ms": search_ms,
        "latency_ms": embedding_ms + search_ms + selection_ms,
    }


def summarize(rows):
    return {
        "questions": len(rows),
        **{
            key: fmean(row[key] for row in rows)
            for key in (
                "recall_at_5",
                "candidate_any_gold",
                "context_any_gold",
                "context_recall",
                "selected_passages",
            )
        },
        "p50_ms": percentile([row["latency_ms"] for row in rows], 0.5),
        "p95_ms": percentile([row["latency_ms"] for row in rows], 0.95),
        "sql_p95_ms": percentile([row["search_ms"] for row in rows], 0.95),
    }


def sql_search(db, query, vector, spec, depth):
    started = perf_counter()
    hits = search_vector(
        db,
        {"query": query, "tenant_id": "wix", "persona": "guest"},
        depth,
        spec,
        query_vector=vector,
    )
    return hits, (perf_counter() - started) * 1000


def run_cases(db, cases, spec, configurations, prepared):
    rows = []
    depths = sorted({depth for depth, _ in configurations})
    for index, case in enumerate(cases):
        query = mask_pii(case.question).text
        if case.row_id not in prepared:
            started = perf_counter()
            vector = embed([query])[0]
            prepared[case.row_id] = (vector, (perf_counter() - started) * 1000)
        vector, embedding_ms = prepared[case.row_id]
        ranked = {
            depth: sql_search(db, query, vector, spec, depth)
            for depth in (depths if index % 2 == 0 else depths[::-1])
        }
        for depth, selector in configurations:
            hits, search_ms = ranked[depth]
            rows.append(
                measure_case(case, hits, selector, depth, embedding_ms, search_ms)
            )
        if (index + 1) % 50 == 0:
            print(f"Scored {index + 1}/{len(cases)}", flush=True)
    return rows


def by_config(rows):
    return {
        f"{depth}:{selector}": summarize(
            [
                row
                for row in rows
                if row["depth"] == depth and row["selector"] == selector
            ]
        )
        for depth, selector in dict.fromkeys(
            (row["depth"], row["selector"]) for row in rows
        )
    }


def recommend_depth(stats, selector):
    shallow, deep = (stats[f"{depth}:{selector}"] for depth in (BASE_DEPTH, DEEP_DEPTH))
    return (
        DEEP_DEPTH
        if deep["context_recall"] - shallow["context_recall"] >= 0.02
        and deep["p95_ms"] <= shallow["p95_ms"] * 1.2
        else BASE_DEPTH
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "data/processed/wix-selection"
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    spec = model_spec()
    all_rows = {}
    with psycopg.connect(database_url()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        _, _, _, source, synthetic = load_cases(ROOT, "synthetic")
        corpus_ids, available = wix_coverage(
            db,
            source["revision"],
            source["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
        )
        if not available:
            raise ValueError("The Wix corpus has no searchable articles")
        dev = random.Random(19).sample(synthetic, 200)
        if any(set(case.gold_ids) - corpus_ids for case in dev):
            raise ValueError("Development gold articles absent from the pinned corpus")
        prepared = {}
        print("Development: selection at depth 20", flush=True)
        selection = run_cases(
            db, dev, spec, [(BASE_DEPTH, s) for s in SELECTORS], prepared
        )
        all_rows["development-selection"] = selection
        stats = by_config(selection)
        # Ties keep the earlier selector, starting with the serving baseline.
        winner = max(
            SELECTORS, key=lambda s: stats[f"{BASE_DEPTH}:{s}"]["context_recall"]
        )
        recommended = BASE_DEPTH
        if stats[f"{BASE_DEPTH}:{winner}"]["candidate_any_gold"] < 1:
            print("Development: paired depth 20 vs 40", flush=True)
            depth_rows = run_cases(
                db, dev, spec, [(BASE_DEPTH, winner), (DEEP_DEPTH, winner)], prepared
            )
            all_rows["development-depth"] = depth_rows
            recommended = recommend_depth(by_config(depth_rows), winner)

        configs = list(dict.fromkeys([(BASE_DEPTH, BASE), (BASE_DEPTH, winner)]))
        if "development-depth" in all_rows:
            # Keep this diagnostic even when depth 40 misses the development gate.
            configs.append((DEEP_DEPTH, winner))
        for cohort in COHORTS[1:]:
            _, _, _, evaluation_source, cases = load_cases(ROOT, cohort)
            if evaluation_source["revision"] != source["revision"]:
                raise ValueError("Wix cohort revision differs from the indexed corpus")
            if any(set(case.gold_ids) - corpus_ids for case in cases):
                raise ValueError("Wix gold articles absent from the pinned corpus")
            print(f"Frozen {cohort}: {configs}", flush=True)
            all_rows[cohort] = run_cases(db, cases, spec, configs, {})

    if model_spec() != spec:
        raise ValueError("Embedding model changed during evaluation")
    report = {
        "dataset": WIX,
        "revision": source["revision"],
        "embedding_model": spec,
        "development_seed": 19,
        "selected_policy": winner,
        "recommended_depth": recommended,
        "sets": {key: by_config(rows) for key, rows in all_rows.items()},
    }
    for key, rows in all_rows.items():
        (args.output_dir / f"{key}.jsonl").write_text(
            "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows),
            encoding="utf-8",
        )
    (args.output_dir / "summary.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
