"""Measure BGE execution options on fixed Wix passage pools."""

import argparse
import gc
import json
import random
from pathlib import Path
from time import perf_counter

import psycopg
from compare_wix_selection import sql_search
from nimbus_api.config import database_url
from nimbus_api.dense import embed, model_spec
from nimbus_api.hybrid import weighted_rrf
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import search_bm25
from rerank import DEFAULT_MODEL, PINNED, PassageReranker, rerank
from run_retrieval_v2 import ROOT, load_cases, score, wix_coverage

SETTINGS = (
    ("eager-8", "eager", False, 8, 40),
    ("sorted-eager-8", "eager", True, 8, 40),
    ("sorted-sdpa-8", "sdpa", True, 8, 40),
    ("sorted-sdpa-16", "sdpa", True, 16, 40),
    ("sorted-sdpa-32", "sdpa", True, 32, 40),
    ("sorted-sdpa-16-top20", "sdpa", True, 16, 20),
    ("sorted-sdpa-8-top8", "sdpa", True, 8, 8),
)


def prepare():
    from compare_wix_article_fusion import EQUAL

    _, _, _, entry, all_cases = load_cases(ROOT, "simulated")
    cases = random.Random(19).sample(all_cases, 4)
    spec = model_spec()
    with psycopg.connect(database_url(), autocommit=True) as db:
        allowed, _ = wix_coverage(
            db,
            entry["revision"],
            entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
        )
        pools = []
        for case in cases:
            query = mask_pii(case.question).text
            dense, _ = sql_search(db, query, embed([query])[0], spec, 40)
            lexical = search_bm25(db, query, "guest", 40, tenant_id="wix")
            pool = weighted_rrf(dense, lexical, EQUAL)[:40]
            if not all(hit["source_path"] in allowed for hit in pool):
                raise ValueError("Pool escaped the pinned Wix corpus")
            pools.append((case, query, pool))
    return entry["revision"], pools


def evaluate(torch, pools, setting):
    name, attention, sort, batch_size, depth = setting
    scorer = PassageReranker(
        device="mps",
        half=True,
        batch_size=batch_size,
        model=DEFAULT_MODEL,
        revision=PINNED[DEFAULT_MODEL],
        attention=attention,
        sort_by_length=sort,
    )
    revisions = scorer.metadata()
    rows = []
    _, query, pool = pools[0]
    rerank(query, pool[:depth], scorer)
    torch.mps.synchronize()
    for case, query, pool in pools:
        hits = pool[:depth]
        started = perf_counter()
        ranked = rerank(query, hits, scorer)
        torch.mps.synchronize()
        elapsed = (perf_counter() - started) * 1000
        article_ids = list(dict.fromkeys(hit["source_path"] for hit in ranked))
        rows.append(
            {
                "question_id": case.row_id,
                "config": name,
                "attention": attention,
                "sorted_by_length": sort,
                "batch_size": batch_size,
                "candidate_passages": len(hits),
                "rerank_ms": elapsed,
                "mps_driver_bytes_after_call": torch.mps.driver_allocated_memory(),
                "gold_ids": case.gold_ids,
                "ranked_article_ids": article_ids[:20],
                **score(article_ids, case.gold_ids),
            }
        )
    max_tokens = scorer.longest_pair
    del scorer
    gc.collect()
    torch.mps.empty_cache()
    return rows, {**revisions, "longest_pair": max_tokens}


def main():
    import torch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if not torch.backends.mps.is_available():
        raise ValueError("A local MPS runtime is required")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    revision, pools = prepare()
    all_rows = []
    details = []
    for setting in SETTINGS:
        try:
            rows, info = evaluate(torch, pools, setting)
        except (RuntimeError, ValueError) as error:
            print(
                f"{setting[0]} failed with {type(error).__name__}: {error}", flush=True
            )
            details.append({"name": setting[0], "error": type(error).__name__})
            gc.collect()
            torch.mps.empty_cache()
            continue
        all_rows.extend(rows)
        details.append({"name": setting[0], **info})
        print(
            f"{setting[0]}: max {max(row['rerank_ms'] for row in rows):.1f} ms",
            flush=True,
        )
    (args.output_dir / "reranker-speed.jsonl").write_text(
        "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in all_rows),
        encoding="utf-8",
    )
    (args.output_dir / "reranker-speed.json").write_text(
        json.dumps(
            {
                "dataset_revision": revision,
                "torch": torch.__version__,
                "settings": details,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
