"""Compare Wix article aggregation and article-level MMR before answer selection."""

import argparse
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from time import perf_counter

import psycopg
from compare_wix_selection import percentile, sql_search
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.dense import embed, model_spec
from nimbus_api.hybrid import weighted_rrf
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import search_bm25, top_k_documents
from run_retrieval_v2 import ROOT, WIX, load_cases, wix_coverage

SEED = 19
K = 5
MMR_LAMBDA = 0.8
POLICIES = ("first-hit", "top-two", "first-hit+mmr", "top-two+mmr")


@dataclass(frozen=True)
class Article:
    id: str
    representative: str
    score: float
    first_rank: int


def rank_articles(hits, *, aggregate=False):
    """Score an article by its best passage or the sum of its two best passages."""
    grouped = {}
    for position, hit in enumerate(hits):
        grouped.setdefault(hit["source_path"], []).append((position, hit))

    ranked = []
    for id_, group in grouped.items():
        best = sorted(group, key=lambda entry: (-entry[1]["score"], entry[0]))
        representative = best[0][1]
        value = (
            sum(hit["score"] for _, hit in best[:2])
            if aggregate
            else representative["score"]
        )
        ranked.append(Article(id_, representative["chunk_id"], value, group[0][0]))
    return sorted(
        ranked, key=lambda article: (-article.score, article.first_rank, article.id)
    )


def diversified_top_k(
    articles, normalized_vectors, *, k=K, relevance_weight=MMR_LAMBDA
):
    """Choose distinct articles using normalized relevance and maximum cosine redundancy."""
    if not articles:
        return []
    scale = articles[0].score or 1.0
    selected = [articles[0]]
    remaining = list(articles[1:])
    redundancy = dict.fromkeys((article.id for article in remaining), 0.0)
    while remaining and len(selected) < k:
        last = normalized_vectors[selected[-1].representative]
        for article in remaining:
            vector = normalized_vectors[article.representative]
            cosine = sum(a * b for a, b in zip(vector, last, strict=True))
            redundancy[article.id] = max(redundancy[article.id], min(1.0, cosine))
        best = max(
            remaining,
            key=lambda article: (
                relevance_weight * article.score / scale
                - (1 - relevance_weight) * redundancy[article.id]
            ),
        )
        selected.append(best)
        remaining.remove(best)
    return selected[:k]


def vectors_for(db, articles):
    ids = sorted({article.representative for article in articles})
    rows = db.execute(
        """
        SELECT c.id::text, c.embedding::text
        FROM chunks c JOIN documents d ON c.document_id = d.id AND c.tenant_id = d.tenant_id
        WHERE c.id = ANY(%s::uuid[]) AND c.tenant_id = 'wix'
          AND d.audience = 'public' AND d.region = 'global' AND NOT c.flagged
        """,
        (ids,),
    ).fetchall()
    if len(rows) != len(ids):
        raise ValueError("Article vectors fell outside Wix public scope")
    result = {}
    for id_, raw in rows:
        if raw is None:
            raise ValueError("Article candidate is missing its embedding")
        vector = json.loads(raw)
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            raise ValueError("Article candidate has a zero embedding")
        result[id_] = [value / norm for value in vector]
    return result


def case_row(case, policy, ids, latency_ms):
    gold = set(case.gold_ids)
    return {
        "id": case.row_id,
        "policy": policy,
        "gold_ids": case.gold_ids,
        "ranked_ids": ids,
        "recall_at_5": len(gold & set(ids[:K])) / len(gold),
        "latency_ms": latency_ms,
    }


def summarize(rows):
    single = [row["recall_at_5"] for row in rows if len(row["gold_ids"]) == 1]
    multi = [row["recall_at_5"] for row in rows if len(row["gold_ids"]) > 1]
    return {
        "questions": len(rows),
        "recall_at_5": fmean(row["recall_at_5"] for row in rows),
        "single_gold": {
            "questions": len(single),
            "recall_at_5": fmean(single) if single else None,
        },
        "multi_gold": {
            "questions": len(multi),
            "recall_at_5": fmean(multi) if multi else None,
        },
        "p95_ms": percentile([row["latency_ms"] for row in rows], 0.95),
    }


def evaluate(db, cases, spec, settings, corpus_ids):
    rows = {policy: [] for policy in POLICIES}
    depth = settings.hybrid_candidate_depth
    for index, case in enumerate(cases, 1):
        if set(case.gold_ids) - corpus_ids:
            raise ValueError("Gold article is outside the pinned corpus")
        query = mask_pii(case.question).text
        started = perf_counter()
        vector = embed([query])[0]
        dense, _ = sql_search(db, query, vector, spec, depth)
        bm25 = search_bm25(db, query, "guest", depth, tenant_id="wix")
        hits = weighted_rrf(dense, bm25, settings.weights)
        retrieval_ms = (perf_counter() - started) * 1000
        if any(hit["source_path"] not in corpus_ids for hit in hits):
            raise ValueError("Ranker returned an article outside the pinned corpus")

        first = [hit["source_path"] for hit in top_k_documents(hits, K)]
        rows["first-hit"].append(case_row(case, "first-hit", first, retrieval_ms))
        started = perf_counter()
        aggregate = rank_articles(hits, aggregate=True)
        aggregate_ms = (perf_counter() - started) * 1000
        rows["top-two"].append(
            case_row(
                case,
                "top-two",
                [article.id for article in aggregate[:K]],
                retrieval_ms + aggregate_ms,
            )
        )

        started = perf_counter()
        original = rank_articles(hits)
        original_ms = (perf_counter() - started) * 1000
        started = perf_counter()
        vectors = vectors_for(db, original + aggregate)
        vector_ms = (perf_counter() - started) * 1000
        for name, rank, rank_ms in (
            ("first-hit+mmr", original, original_ms),
            ("top-two+mmr", aggregate, aggregate_ms),
        ):
            started = perf_counter()
            ids = [article.id for article in diversified_top_k(rank, vectors)]
            elapsed = (
                retrieval_ms + rank_ms + vector_ms + (perf_counter() - started) * 1000
            )
            rows[name].append(case_row(case, name, ids, elapsed))
        if index % 50 == 0:
            print(f"Scored {index}/{len(cases)} questions", flush=True)
    return rows, {policy: summarize(group) for policy, group in rows.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "data/processed/wix-articles"
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    _, _, _, entry, synthetic = load_cases(ROOT, "synthetic")
    _, _, _, sim_entry, simulated = load_cases(ROOT, "simulated")
    if entry["revision"] != sim_entry["revision"]:
        raise ValueError("Wix cohort revisions do not match")
    spec = model_spec()
    settings = load_tenant_config("wix").retrieval
    development = random.Random(SEED).sample(synthetic, 200)
    with psycopg.connect(database_url()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        corpus_ids, _ = wix_coverage(
            db,
            entry["revision"],
            entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
        )
        print("Synthetic development", flush=True)
        dev_rows, dev_stats = evaluate(db, development, spec, settings, corpus_ids)
        winner = max(POLICIES, key=lambda policy: dev_stats[policy]["recall_at_5"])
        print(f"Simulated verification (development winner: {winner})", flush=True)
        sim_rows, sim_stats = evaluate(db, simulated, spec, settings, corpus_ids)
    if model_spec() != spec:
        raise ValueError("Embedding model changed during evaluation")
    report = {
        "dataset": WIX,
        "revision": entry["revision"],
        "embedding_model": spec,
        "seed": SEED,
        "depth_per_ranker": settings.hybrid_candidate_depth,
        "weights": settings.weights.model_dump(),
        "mmr_lambda": MMR_LAMBDA,
        "development_winner": winner,
        "development": dev_stats,
        "simulated": sim_stats,
    }
    for cohort, groups in (("development", dev_rows), ("simulated", sim_rows)):
        (args.output_dir / f"{cohort}.jsonl").write_text(
            "".join(
                json.dumps(row, separators=(",", ":")) + "\n"
                for group in groups.values()
                for row in group
            ),
            encoding="utf-8",
        )
    (args.output_dir / "summary.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
