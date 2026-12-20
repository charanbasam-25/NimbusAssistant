"""Compare pinned Wix rankers and measure finalists without grader contention."""

import argparse
import json
import random
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from queue import Queue
from statistics import fmean
from time import perf_counter

import psycopg
from compare_wix_answers import SAMPLE_SIZE as ANSWER_SAMPLE_SIZE
from compare_wix_answers import SEED as ANSWER_SAMPLE_SEED
from compare_wix_selection import percentile, sql_search
from nimbus_api.config import RetrievalWeights, database_url
from nimbus_api.dense import embed, model_spec
from nimbus_api.hybrid import weighted_rrf
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import search_bm25, top_k_documents
from profile_wix_bm25 import precomputed_candidates, stage
from run_retrieval_v2 import ROOT, WIX, load_cases, score, wix_coverage

DEPTH = 40
SEED = 19
SIZE = 200
LATENCY_COUNT = 48
DENSE_BASELINE = "dense-40"
HYBRID_BASELINE = "chunk-40"
EQUAL = RetrievalWeights(dense=0.5, bm25=0.5)


@dataclass(frozen=True)
class Arm:
    method: str
    depth: int
    constant: int = 60
    weight: float = 0.5
    dense_margin: float | None = None


ARMS = {
    "dense-20": Arm("dense", 20),
    DENSE_BASELINE: Arm("dense", 40),
    "bm25-20": Arm("bm25", 20),
    "bm25-40": Arm("bm25", 40),
    "chunk-20": Arm("chunk", 20),
    HYBRID_BASELINE: Arm("chunk", 40),
    "article-20": Arm("article", 20),
    "article-40": Arm("article", 40),
    "article-40-k20": Arm("article", 40, constant=20),
    "article-40-dense75": Arm("article", 40, weight=0.75),
    "article-40-dense75-k20": Arm("article", 40, constant=20, weight=0.75),
    "article-40-conditional": Arm("article", 40, weight=0.75, dense_margin=0.03),
}


FOLLOW_UP = {
    "article-score-60": Arm("score", 40, weight=0.60),
    "article-score-75": Arm("score", 40, weight=0.75),
    "article-score-90": Arm("score", 40, weight=0.90),
    "article-keep-dense-2": Arm("anchor", 40),
}


def article_rrf(dense, lexical, *, rank_constant, dense_weight):
    """Give each article one vote per retriever, even if the passages differ."""
    rankings = (
        top_k_documents(dense, len(dense)),
        top_k_documents(lexical, len(lexical)),
    )
    scores = {}
    first_rank = {}
    for ranking, weight in zip(rankings, (dense_weight, 1 - dense_weight), strict=True):
        for rank, hit in enumerate(ranking, 1):
            key = hit["source_path"]
            scores[key] = scores.get(key, 0.0) + weight / (rank_constant + rank)
            first_rank[key] = min(first_rank.get(key, rank), rank)
    return sorted(scores, key=lambda key: (-scores[key], first_rank[key], key))


def article_score_fusion(dense, lexical, *, dense_weight):
    """Preserve score gaps by normalizing each retriever within the query."""
    scores = {}
    for hits, weight in ((dense, dense_weight), (lexical, 1 - dense_weight)):
        unique = top_k_documents(hits, len(hits))
        if not unique:
            continue
        low, high = unique[-1]["score"], unique[0]["score"]
        spread = high - low
        for hit in unique:
            strength = (hit["score"] - low) / spread if spread > 0 else 1.0
            key = hit["source_path"]
            scores[key] = scores.get(key, 0.0) + weight * strength
    return sorted(scores, key=lambda key: (-scores[key], key))


def needs_bm25(arm, dense):
    if arm.method == "dense":
        return False
    if arm.dense_margin is None:
        return True
    top = top_k_documents(dense, 2)
    return len(top) < 2 or top[0]["score"] - top[1]["score"] < arm.dense_margin


def article_ids(hits):
    return list(dict.fromkeys(hit["source_path"] for hit in hits))


def rank(arm, dense, lexical):
    dense = dense[: arm.depth]
    lexical = lexical[: arm.depth] if needs_bm25(arm, dense) else []
    if arm.method == "bm25":
        return article_ids(lexical)
    if arm.method == "dense" or not lexical:
        return article_ids(dense)
    if arm.method == "chunk":
        return article_ids(weighted_rrf(dense, lexical, EQUAL))
    if arm.method == "score":
        return article_score_fusion(dense, lexical, dense_weight=arm.weight)
    fused = article_rrf(
        dense, lexical, rank_constant=arm.constant, dense_weight=arm.weight
    )
    if arm.method == "anchor":
        return list(dict.fromkeys(article_ids(dense)[:2] + fused))
    return fused


def splits(synthetic):
    permuted = random.Random(SEED).sample(synthetic, len(synthetic))
    # Preserve the same seeded development cohort as the previous sweep.
    development = random.Random(SEED).sample(synthetic, SIZE)
    prior_answers = random.Random(ANSWER_SAMPLE_SEED).sample(
        synthetic, ANSWER_SAMPLE_SIZE
    )
    used = {gold for case in development + prior_answers for gold in case.gold_ids}
    fresh = [case for case in permuted if used.isdisjoint(case.gold_ids)][:SIZE]
    if len(fresh) != SIZE:
        raise ValueError("Wix synthetic cohort cannot supply a disjoint check")
    return development, fresh


def checked_ids(hits, allowed_ids):
    ids = article_ids(hits)
    if not set(ids).issubset(allowed_ids):
        raise ValueError("Retrieval returned an article outside the pinned Wix corpus")
    return ids


def recall(ids, gold, k):
    return len(set(ids[:k]) & set(gold)) / len(gold)


def quality_row(case, name, dense, lexical):
    arm = ARMS[name]
    lexical_used = needs_bm25(arm, dense[: arm.depth])
    results = rank(arm, dense, lexical)
    dense_ids = article_ids(dense[: arm.depth]) if arm.method != "bm25" else []
    lexical_ids = article_ids(lexical[: arm.depth]) if lexical_used else []
    gold_ranks = {key: None for key in case.gold_ids}
    for position, id_ in enumerate(results[:40], start=1):
        if id_ in gold_ranks:
            gold_ranks[id_] = position
    return {
        "question_id": case.row_id,
        "arm": name,
        "gold_ranks": gold_ranks,
        **score(results, set(case.gold_ids)),
        "recall_at_20": recall(results, case.gold_ids, 20),
        "context_recall_7_distinct": recall(results, case.gold_ids, 7),
        "union_recall": len(set(case.gold_ids) & set(dense_ids + lexical_ids))
        / len(case.gold_ids),
        "dense_distinct": len(dense_ids),
        "lexical_distinct": len(lexical_ids),
        "lexical_used": lexical_used,
    }


def quality(cases, names, spec, allowed_ids):
    groups = {name: [] for name in names}
    with psycopg.connect(database_url(), autocommit=True) as db:
        for i, case in enumerate(cases, 1):
            if not set(case.gold_ids).issubset(allowed_ids):
                raise ValueError("Gold mapping is outside the pinned catalog")
            query = mask_pii(case.question).text
            dense, _ = sql_search(db, query, embed([query])[0], spec, DEPTH)
            lexical = search_bm25(db, query, "guest", DEPTH, tenant_id="wix")
            checked_ids(dense, allowed_ids)
            checked_ids(lexical, allowed_ids)
            for name in names:
                groups[name].append(quality_row(case, name, dense, lexical))
            if i % 50 == 0:
                print(f"Quality {i}/{len(cases)}", flush=True)
    return groups


def quality_summary(rows):
    return {
        **{
            key: fmean(row[key] for row in rows)
            for key in (
                "recall_at_5",
                "recall_at_20",
                "mrr",
                "ndcg_at_10",
                "union_recall",
                "context_recall_7_distinct",
                "lexical_used",
            )
        },
        **{
            key: {
                "questions": len(group),
                "recall_at_5": fmean(row["recall_at_5"] for row in group)
                if group
                else None,
            }
            for key, group in (
                ("single", [row for row in rows if len(row["gold_ranks"]) == 1]),
                ("multi", [row for row in rows if len(row["gold_ranks"]) > 1]),
            )
        },
    }


def finalists(development):
    stats = {name: quality_summary(rows) for name, rows in development.items()}

    def priority(name):
        row = stats[name]
        return row["recall_at_5"], row["mrr"], row["ndcg_at_10"]

    always = max(
        (
            name
            for name, arm in ARMS.items()
            if arm.method == "article" and arm.dense_margin is None
        ),
        key=priority,
    )
    return (DENSE_BASELINE, HYBRID_BASELINE, always, "article-40-conditional")


def paired_interval(challenger, baseline, samples=3000):
    if [row["question_id"] for row in challenger] != [
        row["question_id"] for row in baseline
    ]:
        raise ValueError("Cannot bootstrap unpaired cases")
    changes = [
        after["recall_at_5"] - before["recall_at_5"]
        for after, before in zip(challenger, baseline, strict=True)
    ]
    rng = random.Random(SEED)
    means = sorted(fmean(rng.choices(changes, k=len(changes))) for _ in range(samples))
    return {
        "delta": fmean(changes),
        "ci95": [means[int(samples * 0.025)], means[int(samples * 0.975)]],
        "improved": sum(delta > 0 for delta in changes),
        "worsened": sum(delta < 0 for delta in changes),
    }


def latency_case(case, name, spec, allowed_ids, connections):
    policy, separator, _ = name.partition("+postings")
    arm = ARMS[policy]
    started = perf_counter()
    query = mask_pii(case.question).text
    dense, lexical = [], []
    embedding_ms = dense_ms = bm25_ms = 0.0
    db = connections.get()
    connection_ms = (perf_counter() - started) * 1000
    try:
        if arm.method != "bm25":
            before_embed = perf_counter()
            vector = embed([query])[0]
            embedding_ms = (perf_counter() - before_embed) * 1000
            dense, dense_ms = sql_search(db, query, vector, spec, arm.depth)
        if needs_bm25(arm, dense):
            before_bm25 = perf_counter()
            lexical = (
                precomputed_candidates(db, query, arm.depth)
                if separator
                else search_bm25(db, query, "guest", arm.depth, tenant_id="wix")
            )
            bm25_ms = (perf_counter() - before_bm25) * 1000
        before_rank = perf_counter()
        ranked = rank(arm, dense, lexical)
        if not set(ranked).issubset(allowed_ids):
            raise ValueError(
                "Latency probe returned an article outside the pinned corpus"
            )
        fusion_ms = (perf_counter() - before_rank) * 1000
    finally:
        connections.put(db)
    return {
        "question_id": case.row_id,
        "arm": name,
        "connection_ms": connection_ms,
        "embedding_ms": embedding_ms,
        "dense_ms": dense_ms,
        "bm25_ms": bm25_ms,
        "fusion_ms": fusion_ms,
        "latency_ms": (perf_counter() - started) * 1000,
    }


def latency_batch(probes, name, concurrency, spec, allowed_ids):
    connections = Queue(maxsize=concurrency)
    with ExitStack() as stack:
        for _ in range(concurrency):
            db = stack.enter_context(psycopg.connect(database_url()))
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            stack.callback(db.rollback)
            if name.endswith("+postings"):
                stage(db)
                # Verify the lookup with the same snapshot before timing requests.
                sample = mask_pii(probes[0].question).text
                current = search_bm25(db, sample, "guest", DEPTH, tenant_id="wix")
                trial = precomputed_candidates(db, sample, DEPTH)
                if [hit["chunk_id"] for hit in current] != [
                    hit["chunk_id"] for hit in trial
                ]:
                    raise ValueError("Lookup parity failed in the latency snapshot")
            connections.put(db)
        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            measure = partial(
                latency_case,
                name=name,
                spec=spec,
                allowed_ids=allowed_ids,
                connections=connections,
            )
            list(executor.map(measure, probes[:4]))
            return list(executor.map(measure, probes))


def check_catalog(entry):
    with psycopg.connect(database_url()) as db:
        allowed_ids, _ = wix_coverage(
            db,
            entry["revision"],
            entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
        )
    return allowed_ids


def save_rows(output, filename, rows):
    (output / filename).write_text(
        "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )


def save_summary(output, filename, summary):
    (output / filename).write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("quality", "latency"), required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--follow-up", action="store_true")
    args = parser.parse_args()
    if args.follow_up:
        ARMS.update(FOLLOW_UP)
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    _, _, _, entry, simulated = load_cases(ROOT, "simulated")
    spec = model_spec()
    allowed_ids = check_catalog(entry)
    if args.stage == "quality":
        _, _, _, dev_entry, synthetic = load_cases(ROOT, "synthetic")
        if dev_entry["revision"] != entry["revision"]:
            raise ValueError("Cohorts do not use the same pinned corpus")
        development, fresh = splits(synthetic)
        cohorts = {}
        print("Development", flush=True)
        cohorts["development"] = quality(development, ARMS, spec, allowed_ids)
        names = finalists(cohorts["development"])
        if args.follow_up:
            best = max(
                FOLLOW_UP,
                key=lambda name: tuple(
                    fmean(row[metric] for row in cohorts["development"][name])
                    for metric in ("recall_at_5", "mrr", "ndcg_at_10")
                ),
            )
            names = (DENSE_BASELINE, HYBRID_BASELINE, best, "article-40-conditional")
        for key, cases in (("simulated", simulated), ("fresh_synthetic", fresh)):
            print(f"{key}: fixed finalists {names}", flush=True)
            cohorts[key] = quality(cases, names, spec, allowed_ids)
        if model_spec() != spec:
            raise ValueError("Embedding model changed during quality evaluation")
        summary = {
            "dataset": WIX,
            "revision": entry["revision"],
            "embedding": spec,
            "selection_seed": SEED,
            "finalists": names,
        }
        for key, groups in cohorts.items():
            save_rows(
                output,
                f"{key}.jsonl",
                (row for rows in groups.values() for row in rows),
            )
            summary[key] = {
                name: quality_summary(rows) for name, rows in groups.items()
            }
            if key != "development":
                summary[f"{key}_paired"] = {
                    name: {
                        control: paired_interval(rows, groups[control])
                        for control in (DENSE_BASELINE, HYBRID_BASELINE)
                    }
                    for name, rows in groups.items()
                    if name not in (DENSE_BASELINE, HYBRID_BASELINE)
                }
        save_summary(output, "quality.json", summary)
        return

    setup = json.loads((output / "quality.json").read_text(encoding="utf-8"))
    if setup["revision"] != entry["revision"] or setup["embedding"] != spec:
        raise ValueError("Latency setup does not match the quality run")
    probes = random.Random(SEED).sample(simulated, LATENCY_COUNT)
    rows = []
    candidates = setup["finalists"]
    if args.follow_up:
        winner = candidates[2]
        candidates = [DENSE_BASELINE, HYBRID_BASELINE, winner, f"{winner}+postings"]
    else:
        candidates = candidates + [f"{name}+postings" for name in candidates[1:3]]
    for concurrency in (1, 4):
        for name in candidates[:: 1 if concurrency == 1 else -1]:
            batch = latency_batch(probes, name, concurrency, spec, allowed_ids)
            rows.extend({**row, "concurrency": concurrency} for row in batch)
            print(
                f"Latency {name} x{concurrency}: "
                f"{percentile([r['latency_ms'] for r in batch], 0.95):.1f} ms",
                flush=True,
            )
    if model_spec() != spec:
        raise ValueError("Embedding model changed during latency evaluation")
    save_rows(output, "latency.jsonl", rows)


if __name__ == "__main__":
    main()
