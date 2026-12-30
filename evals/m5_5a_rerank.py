"""Run the locked M5.5a reranker comparison once, using local models only."""

import json
from statistics import fmean
from time import perf_counter

import psycopg
from compare_wix_selection import percentile
from m5_5a_chunking import REPORTS, split_cases
from nimbus_api.access import can_see
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.dense import select_answer_evidence
from nimbus_api.hybrid import (
    hybrid_inputs,
    promote_article_heads,
    rank_answer_articles,
    rerank_order,
)
from nimbus_api.pii import mask_pii
from nimbus_api.reranker import MODELS, load_model, rerank_articles
from run_retrieval_v2 import ROOT, load_cases, score, wix_coverage
from verify_wix_holdout_v2 import load_locked

ARMS = {"r1": ("bge-v2-m3", 15), "r2": ("bge-v2-m3", 10), "r3": ("minilm", 15)}


def evaluate(db, case, settings, arms, allowed):
    query = mask_pii(case.question).text
    start = perf_counter()
    dense, lexical = hybrid_inputs(
        db,
        query,
        "guest",
        "wix",
        settings.weights,
        depth=settings.hybrid_candidate_depth,
        prefer_postings=True,
    )
    order, fused = rank_answer_articles(
        query, dense, lexical, settings.weights, mode=settings.answer_mode
    )
    shared = perf_counter() - start
    for hit in fused:
        scope = hit["classification"]
        if hit["source_path"] not in allowed or not can_see(
            "guest", scope["audience"], scope["region"]
        ):
            raise ValueError("Out of scope passage")
    for arm, config in arms.items():
        start = perf_counter()
        ranked = rerank_order(query, order, fused, config)
        stage = perf_counter() - start if arm != "baseline" else 0
        start = perf_counter()
        hits = promote_article_heads(fused, ranked, config.top_k)
        selected = select_answer_evidence(
            hits, config.top_k, selection=config.answer_selection
        )
        retrieval = (shared + perf_counter() - start) * 1000
        if set(ranked) != set(order) or len(ranked) != len(order):
            raise ValueError("Candidate pool changed")
        metrics = score(ranked, case.gold_ids)
        yield {
            "question_id": case.row_id,
            "gold_ids": case.gold_ids,
            "arm": arm,
            "ranked_ids": ranked[:20],
            "selected_chunks": [h["chunk_id"] for h in selected],
            "recall_at_5": metrics["recall_at_5"],
            "mrr_at_20": metrics["mrr"],
            "retrieval_ms": retrieval,
            "rerank_ms": stage * 1000,
            "latency_ms": retrieval + stage * 1000,
        }


def summary(rows, arm):
    subset = [row for row in rows if row["arm"] == arm]
    return [
        fmean(row["recall_at_5"] for row in subset),
        fmean(row["mrr_at_20"] for row in subset),
        *(
            percentile([row[key] for row in subset], 0.95)
            for key in ("retrieval_ms", "rerank_ms", "latency_ms")
        ),
    ]


def run_set(db, name, cases, settings, arms, allowed):
    expected = {"dev": 100, "verify": 100, "expert": 200, "holdout-v2": 40}
    if len(cases) != expected[name] or any(set(c.gold_ids) - allowed for c in cases):
        raise ValueError("Unexpected cases or gold articles")
    path = REPORTS / f"m5-5a-rerank-{name}.jsonl"
    rows = []
    with path.open("x") as target:
        for i, case in enumerate(cases, 1):
            for row in evaluate(db, case, settings, arms, allowed):
                rows.append(row)
                target.write(json.dumps(row, separators=(",", ":")) + "\n")
            target.flush()
            if i % 20 == 0:
                print(name, i, flush=True)
    result = {arm: summary(rows, arm) for arm in arms}
    print(name, result, flush=True)
    return result


def main():
    import torch

    entry, sets = split_cases()
    settings = load_tenant_config("wix").retrieval
    if (
        settings.rerank,
        settings.answer_mode,
        settings.top_k,
        settings.answer_selection,
        settings.answer_max_tokens,
    ) != ("none", "hybrid-article-score", 5, "5+siblings", 768):
        raise ValueError("Serving baseline changed")
    arms = {"baseline": settings}
    for arm, (name, depth) in ARMS.items():
        arms[arm] = settings.model_copy(
            update={"rerank": name, "rerank_depth": depth, "rerank_token_cap": 256}
        )
    for name in MODELS:
        _, model = load_model(name)
        if model.device.type != "mps":
            raise RuntimeError("MPS required")
        print(name, model.device, model.dtype, flush=True)
    warm = [
        {"source_path": str(i), "content": "Local warmup " * 150} for i in range(15)
    ]
    for arm in ARMS:
        rerank_articles("warmup", warm, arms[arm])
    torch.mps.synchronize()
    with psycopg.connect(database_url()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        allowed, _ = wix_coverage(db, entry["revision"], 6221)
        dev = run_set(db, "dev", sets["dev"], settings, arms, allowed)
        winner = max(ARMS, key=lambda a: (dev[a][0], dev[a][1], -dev[a][-1]))
        print("Dev winner", winner, flush=True)
        picked = {"baseline": settings, winner: arms[winner]}
        run_set(db, "verify", sets["verify"], settings, picked, allowed)
        run_set(db, "expert", load_cases(ROOT, "expert")[-1], settings, picked, allowed)
        run_set(db, "holdout-v2", load_locked(entry)[0], settings, picked, allowed)


if __name__ == "__main__":
    main()
