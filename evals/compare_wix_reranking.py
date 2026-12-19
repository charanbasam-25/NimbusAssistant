"""Compare pinned BGE reranking, plain hybrid, and MMR with paired Wix queries."""

import argparse
import json
import math
import random
from pathlib import Path
from statistics import fmean
from time import perf_counter

import psycopg
from compare_wix_article_ranking import diversified_top_k, rank_articles, vectors_for
from compare_wix_selection import percentile, sql_search
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.dense import embed, model_spec
from nimbus_api.hybrid import weighted_rrf
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import search_bm25, top_k_documents
from rerank import DEFAULT_MODEL, PINNED, PassageReranker, rerank
from run_retrieval_v2 import ROOT, WIX, load_cases, wix_coverage

SEED = 19
DEV_SIZE = 60
DEPTH = 40
MIN_GAIN = 0.03
P95_LIMIT = 500


def case_metrics(hits, gold):
    ids = [hit["source_path"] for hit in top_k_documents(hits, 20)]
    return metrics_for_ids(ids, gold)


def metrics_for_ids(ids, gold):
    gold = set(gold)
    ids = list(dict.fromkeys(ids))[:20]
    return {
        "ranked_ids": ids,
        "recall_at_5": len(gold & set(ids[:5])) / len(gold),
        "mrr_at_20": next(
            (1 / rank for rank, id_ in enumerate(ids, 1) if id_ in gold), 0.0
        ),
    }


def summarize(rows, mode):
    measures = [row["modes"][mode] for row in rows]
    return {
        "questions": len(measures),
        "recall_at_5": fmean(row["recall_at_5"] for row in measures),
        "mrr_at_20": fmean(row["mrr_at_20"] for row in measures),
        "p95_ms": percentile([row["latency_ms"] for row in measures], 0.95),
    }


def promotion(base, contender):
    gain = contender["recall_at_5"] - base["recall_at_5"]
    recall_ok = gain >= MIN_GAIN or math.isclose(gain, MIN_GAIN, abs_tol=1e-12)
    latency_ok = contender["p95_ms"] < P95_LIMIT
    return {
        "gain": gain,
        "recall_ok": recall_ok,
        "latency_ok": latency_ok,
        "enable": recall_ok and latency_ok,
    }


def evaluate_case(db, case, settings, spec, scorer, corpus_ids):
    query = mask_pii(case.question).text
    started = perf_counter()
    vector = embed([query])[0]
    dense, _ = sql_search(db, query, vector, spec, settings.hybrid_candidate_depth)
    bm25 = search_bm25(
        db, query, "guest", settings.hybrid_candidate_depth, tenant_id="wix"
    )
    fused = weighted_rrf(dense, bm25, settings.weights)
    if {hit["source_path"] for hit in fused} - corpus_ids:
        raise ValueError("Retriever returned a passage outside Wix public scope")
    candidates = fused[:DEPTH]
    retrieval_ms = (perf_counter() - started) * 1000
    plain = case_metrics(candidates, case.gold_ids)
    live = case_metrics(fused, case.gold_ids)
    started = perf_counter()
    articles = rank_articles(candidates)
    vectors = vectors_for(db, articles)
    head = [article.id for article in diversified_top_k(articles, vectors)]
    # MMR only chooses the first five. Preserve the first-hit tail for MRR@20.
    mmr_ids = head + [article.id for article in articles if article.id not in head]
    mmr = metrics_for_ids(mmr_ids, case.gold_ids)
    mmr_elapsed = (perf_counter() - started) * 1000
    started = perf_counter()
    bge = case_metrics(rerank(query, candidates, scorer), case.gold_ids)
    rerank_ms = (perf_counter() - started) * 1000
    return {
        "id": case.row_id,
        "gold_ids": case.gold_ids,
        "candidate_chunks": len(candidates),
        "live_plain_top5_differs": plain["ranked_ids"][:5] != live["ranked_ids"][:5],
        "bge_stage_ms": rerank_ms,
        "modes": {
            "plain": {**plain, "latency_ms": retrieval_ms},
            "mmr": {**mmr, "latency_ms": retrieval_ms + mmr_elapsed},
            "bge": {**bge, "latency_ms": retrieval_ms + rerank_ms},
        },
    }


def evaluate(db, cases, settings, spec, scorer, corpus_ids, path):
    existing = (
        {
            row["id"]: row
            for row in map(json.loads, path.read_text(encoding="utf-8").splitlines())
        }
        if path.exists()
        else {}
    )
    with path.open("a", encoding="utf-8") as target:
        for index, case in enumerate(cases, 1):
            if case.row_id not in existing:
                row = evaluate_case(db, case, settings, spec, scorer, corpus_ids)
                existing[case.row_id] = row
                target.write(json.dumps(row, separators=(",", ":")) + "\n")
                target.flush()
            if index % 10 == 0:
                print(f"{path.stem}: {index}/{len(cases)}", flush=True)
    return [existing[case.row_id] for case in cases]


def main():
    import torch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "data/processed/wix-reranker"
    )
    parser.add_argument("--batch-size", type=int, choices=(4, 8, 12, 16), default=8)
    args = parser.parse_args()
    if not torch.backends.mps.is_available():
        raise RuntimeError("Mac GPU (MPS) is unavailable for the reranker benchmark")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    _, _, _, entry, synthetic = load_cases(ROOT, "synthetic")
    _, _, _, sim_entry, simulated = load_cases(ROOT, "simulated")
    if entry["revision"] != sim_entry["revision"]:
        raise ValueError("Wix cohort revisions do not match")
    spec = model_spec()
    settings = load_tenant_config("wix").retrieval
    scorer = PassageReranker(
        device="mps",
        half=True,
        batch_size=args.batch_size,
        model=DEFAULT_MODEL,
        revision=PINNED[DEFAULT_MODEL],
    )
    rerank(
        "reranker warmup",
        [
            {"chunk_id": str(index), "heading": "Fixture", "content": "A local warmup."}
            for index in range(args.batch_size)
        ],
        scorer,
    )
    dev = random.Random(SEED).sample(synthetic, DEV_SIZE)
    info = {
        "dataset": WIX,
        "revision": entry["revision"],
        "seed": SEED,
        "embedding_model": spec,
        "reranker_config": scorer.metadata(),
        "development_ids": [case.row_id for case in dev],
        "simulated_ids": [case.row_id for case in simulated],
        "depth_per_ranker": settings.hybrid_candidate_depth,
        "candidate_limit": DEPTH,
        "weights": settings.weights.model_dump(),
    }
    setup = args.output_dir / "run.json"
    encoded = json.dumps(info, indent=2) + "\n"
    if setup.exists() and setup.read_text(encoding="utf-8") != encoded:
        raise ValueError(
            "Reranker benchmark settings changed. Use a fresh output directory."
        )
    setup.write_text(encoded, encoding="utf-8")
    report = dict(info)
    with psycopg.connect(database_url()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        ids, _ = wix_coverage(
            db,
            entry["revision"],
            entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
        )
        for name, cases in (("development", dev), ("simulated", simulated)):
            if {id_ for case in cases for id_ in case.gold_ids} - ids:
                raise ValueError("Gold articles absent from the pinned corpus")
            print(f"Scoring {len(cases)} {name} Wix questions", flush=True)
            rows = evaluate(
                db,
                cases,
                settings,
                spec,
                scorer,
                ids,
                args.output_dir / f"{name}.jsonl",
            )
            report[name] = {
                mode: summarize(rows, mode) for mode in ("plain", "mmr", "bge")
            }
            report[name]["bge_stage_p95_ms"] = percentile(
                [r["bge_stage_ms"] for r in rows], 0.95
            )
            report[name]["plain_top5_cutoff_changes"] = sum(
                r["live_plain_top5_differs"] for r in rows
            )

    if model_spec() != spec:
        raise ValueError("Embedding model changed while running the benchmark")
    report["reranker"] = scorer.metadata()
    report["decision"] = promotion(
        report["simulated"]["plain"], report["simulated"]["bge"]
    )
    (args.output_dir / "summary.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                k: report[k]
                for k in ("development", "simulated", "reranker", "decision")
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
