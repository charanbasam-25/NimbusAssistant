"""Measure refreshed Wix BM25 and score fusion using real request transactions."""

import argparse
import json
import random
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from time import perf_counter

import psycopg
from compare_wix_article_fusion import FOLLOW_UP, rank
from compare_wix_selection import percentile
from nimbus_api.bm25_postings import lookup, refresh
from nimbus_api.config import database_url
from nimbus_api.dense import dense_candidates
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import search_bm25
from run_retrieval_v2 import ROOT, load_cases

ARM = FOLLOW_UP["article-score-60"]


def measure(case, cached):
    started = perf_counter()
    query = mask_pii(case.question).text
    with psycopg.connect(database_url()) as db:
        dense = dense_candidates(db, query, "R1", "wix", limit=ARM.depth)
        lexical_started = perf_counter()
        if cached:
            lexical = lookup(db, query, "R1", ARM.depth)
            if lexical is None:
                raise ValueError("Expected a fresh published snapshot")
        else:
            lexical = search_bm25(db, query, "R1", ARM.depth, tenant_id="wix")
        lexical_ms = (perf_counter() - lexical_started) * 1000
        ids = rank(ARM, dense, lexical)
    return {
        "question_id": case.row_id,
        "cached": cached,
        "top_five": ids[:5],
        "lexical_ms": lexical_ms,
        "retrieval_ms": (perf_counter() - started) * 1000,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    _, _, _, _, cases = load_cases(ROOT, "simulated")
    probes = random.Random(19).sample(cases, 48)
    if not refresh():
        raise SystemExit("Refresh failed to publish")
    rows = []
    for concurrency in (1, 4):
        by_mode = {}
        for cached in [False, True] if concurrency == 1 else [True, False]:
            run = partial(measure, cached=cached)
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(run, probes[:4]))
                samples = list(pool.map(run, probes))
            rows.extend(dict(row, concurrency=concurrency) for row in samples)
            by_mode[cached] = [r["top_five"] for r in samples]
            latency = percentile([r["retrieval_ms"] for r in samples], 0.95)
            print(
                f"concurrency={concurrency} cached={cached}: p95 {latency:.1f} ms",
                flush=True,
            )
        if by_mode[True] != by_mode[False]:
            raise ValueError("Cached and live fusion disagree")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
