"""Run the locked rewrite comparison. Replay uses cached outputs and original timings."""

import json
from statistics import fmean
from time import perf_counter

import psycopg
from compare_wix_selection import percentile
from m5_5a_chunking import REPORTS, split_cases
from m5_5a_rewrite_cache import RewriteCache
from nimbus_api.access import can_see
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.dense import select_answer_evidence
from nimbus_api.hybrid import hybrid_inputs, promote_article_heads, rank_queries
from nimbus_api.pii import mask_pii
from nimbus_api.query_rewrite import rewrite_query
from run_retrieval_v2 import ROOT, load_cases, score, wix_coverage
from verify_wix_holdout_v2 import load_locked

ARMS = {"q1": "rewrite", "q2": "fuse", "q3": "hyde"}
SIZES = {"dev": 100, "verify": 100, "expert": 200, "holdout-v2": 40}


def evaluate(db, case, arms, allowed, cache, *, live=False):
    query = mask_pii(case.question).text
    searches = {}
    for arm, settings in arms.items():
        rewrite_ms = 0
        key = None
        rewritten = query
        if arm != "baseline":
            source = cache[arm] if live else cache
            kind = "hyde" if settings.query_rewrite == "hyde" else "rewrite"
            record = source.get(query, kind, live=live)
            key = record["key"]
            rewrite_ms = record["rewrite_ms"]
            rewritten = rewrite_query(
                query,
                settings.query_rewrite,
                generator=lambda *_, output=record["output"]: output,
            )

        reused_ms = 0

        def search(text, dense_query=None, settings=settings):
            nonlocal reused_ms
            pair = (text, dense_query)
            if pair not in searches:
                start = perf_counter()
                hits = hybrid_inputs(
                    db,
                    text,
                    "guest",
                    "wix",
                    settings.weights,
                    depth=settings.hybrid_candidate_depth,
                    prefer_postings=True,
                    dense_query=dense_query,
                )
                searches[pair] = hits, (perf_counter() - start) * 1000
            else:
                reused_ms += searches[pair][1]
            return searches[pair][0]

        start = perf_counter()
        order, fused = rank_queries(query, rewritten, settings, search)
        hits = promote_article_heads(fused, order, settings.top_k)
        selected = select_answer_evidence(
            hits, settings.top_k, selection=settings.answer_selection
        )
        retrieval = (perf_counter() - start) * 1000
        # Charge a shared search once per arm, including both searches for q2.
        retrieval += reused_ms
        for hit in fused:
            scope = hit["classification"]
            if hit["source_path"] not in allowed or not can_see(
                "guest", scope["audience"], scope["region"]
            ):
                raise ValueError("Out of scope passage")
        metrics = score(order, case.gold_ids)
        yield {
            "question_id": case.row_id,
            "arm": arm,
            "gold_ids": case.gold_ids,
            "ranked_ids": order[:20],
            "selected_chunks": [h["chunk_id"] for h in selected],
            "cache_key": key,
            "finish_reason": record.get("finish_reason") if key else None,
            "fallback": arm != "baseline" and rewritten == query,
            "recall_at_5": metrics["recall_at_5"],
            "mrr_at_20": metrics["mrr"],
            "rewrite_ms": rewrite_ms,
            "retrieval_ms": retrieval,
            "latency_ms": retrieval + rewrite_ms,
        }


def summary(rows, arm):
    subset = [row for row in rows if row["arm"] == arm]
    return [
        fmean(row["recall_at_5"] for row in subset),
        fmean(row["mrr_at_20"] for row in subset),
        *(
            percentile([row[key] for row in subset], 0.95)
            for key in ("rewrite_ms", "retrieval_ms", "latency_ms")
        ),
    ]


def run_set(db, name, cases, arms, allowed, cache, *, prefix="rewrite", live=False):
    if len(cases) != SIZES.get(name, 28 if name == "holdout-v3" else None) or any(
        set(c.gold_ids) - allowed for c in cases
    ):
        raise ValueError("Unexpected cases or gold articles")
    path = REPORTS / f"m5-5a-{prefix}-{name}.jsonl"
    rows = []
    if path.exists():
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        if [(r["question_id"], r["arm"]) for r in rows] != [
            (case.row_id, arm)
            for case in cases[: len(rows) // len(arms)]
            for arm in arms
        ]:
            raise ValueError("Existing results do not match the locked run")
    with path.open("a") as target:
        for index, case in enumerate(
            cases[len(rows) // len(arms) :], len(rows) // len(arms) + 1
        ):
            batch = list(evaluate(db, case, arms, allowed, cache, live=live))
            rows.extend(batch)
            target.write(
                "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in batch)
            )
            target.flush()
            if index % 10 == 0:
                print(name, index, flush=True)
    result = {arm: summary(rows, arm) for arm in arms}
    print(name, result, flush=True)
    return result


def main():
    entry, sets = split_cases()
    settings = load_tenant_config("wix").retrieval
    if (
        settings.query_rewrite,
        settings.rerank,
        settings.answer_mode,
        settings.top_k,
        settings.answer_selection,
        settings.answer_max_tokens,
    ) != ("none", "none", "hybrid-article-score", 5, "5+siblings", 768):
        raise ValueError("Serving baseline changed")
    arms = {"baseline": settings}
    for arm, mode in ARMS.items():
        arms[arm] = settings.model_copy(update={"query_rewrite": mode})
    cache = RewriteCache()
    with psycopg.connect(database_url()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        allowed, _ = wix_coverage(db, entry["revision"], 6221)
        dev = run_set(db, "dev", sets["dev"], arms, allowed, cache)
        winner = max(ARMS, key=lambda a: (dev[a][0], dev[a][1], -dev[a][-1]))
        print("Dev winner", winner, flush=True)
        picked = {"baseline": settings, winner: arms[winner]}
        run_set(db, "verify", sets["verify"], picked, allowed, cache)
        run_set(db, "expert", load_cases(ROOT, "expert")[-1], picked, allowed, cache)
        run_set(db, "holdout-v2", load_locked(entry)[0], picked, allowed, cache)


if __name__ == "__main__":
    main()
