"""Select answer ranking on simulated cases, then replay the locked holdout once."""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from statistics import fmean
from time import perf_counter

import psycopg
from compare_wix_selection import percentile
from nimbus_api.access import can_see
from nimbus_api.bm25_postings import lookup
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.dense import dense_candidates, model_spec
from nimbus_api.hybrid import rank_answer_articles
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import top_k_documents
from run_retrieval_v2 import ROOT, Case, load_cases, score, wix_coverage

CANDIDATES = (
    "hybrid-article-score",
    "hybrid-title-tie",
    "hybrid-article-score-title-tie",
)
BASELINES = ("dense", "hybrid")


def load_locked(entry, path=ROOT / "evals/fixtures/wix-holdout-v2.jsonl"):
    path = Path(path)
    lock = json.loads(path.with_suffix(".lock.json").read_bytes())
    payload = path.read_bytes()
    if (
        hashlib.sha256(payload).hexdigest() != lock["sha256"]
        or entry["revision"] != lock["dataset_revision"]
    ):
        raise ValueError("Holdout lock or corpus revision mismatch")
    all_cases = [json.loads(line) for line in payload.splitlines()]
    cases = [
        Case(
            row["case"],
            row["question"],
            tuple(item["id"] for item in row["evidence"]),
            True,
        )
        for row in all_cases
        if row["answerable"]
    ]
    if len(cases) != lock["answerable"]:
        raise ValueError("Unexpected answerable count in locked holdout")
    return cases, lock["sha256"]


def evaluate(cases, modes, config, allowed):
    rows = []
    for index, case in enumerate(cases, 1):
        query = mask_pii(case.question).text
        started = perf_counter()
        with psycopg.connect(database_url()) as db:
            dense = dense_candidates(
                db, query, "R1", "wix", limit=config.hybrid_candidate_depth
            )
            dense_ms = (perf_counter() - started) * 1000
            lexical = lookup(db, query, "R1", config.hybrid_candidate_depth)
            if lexical is None:
                raise ValueError(
                    "Refresh the Wix postings snapshot before the benchmark"
                )
            hybrid_ms = (perf_counter() - started) * 1000
        for hit in dense + lexical:
            cls = hit["classification"]
            if hit["source_path"] not in allowed or not can_see(
                "R1", cls["audience"], cls["region"]
            ):
                raise ValueError("Retrieved evidence outside the allowed corpus")
        for mode in modes:
            before = perf_counter()
            if mode == "dense":
                ids = [hit["source_path"] for hit in top_k_documents(dense, 20)]
                shared_ms = dense_ms
            else:
                ids, _ = rank_answer_articles(
                    query, dense, lexical, config.weights, mode=mode
                )
                shared_ms = hybrid_ms
            latency = shared_ms + (perf_counter() - before) * 1000
            rows.append(
                dict(
                    case=case.row_id,
                    mode=mode,
                    ids=ids[:20],
                    latency_ms=latency,
                    gold_ids=case.gold_ids,
                    **score(ids, set(case.gold_ids)),
                )
            )
        if index % 40 == 0:
            print(f"Evaluated {index}/{len(cases)} cases", flush=True)
    return rows


def summarize(rows, modes):
    result = {}
    for mode in modes:
        group = [r for r in rows if r["mode"] == mode]
        result[mode] = {
            **{
                key: fmean(row[key] for row in group)
                for key in ("recall_at_5", "mrr", "ndcg_at_10")
            },
            "p95_ms": percentile([row["latency_ms"] for row in group], 0.95),
        }
    return result


def latency_replay(cases, config, allowed, output, winner):
    """Re-time the selected ranker without changing the locked quality result."""
    saved = {
        row["case"]: row["ids"]
        for row in map(json.loads, (output / "holdout.jsonl").read_bytes().splitlines())
        if row["mode"] == winner
    }
    rows = []
    run = partial(evaluate, modes=(winner,), config=config, allowed=allowed)
    for concurrency in (1, 4):
        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            list(executor.map(run, ([case] for case in cases[:4])))
            batch = [
                row
                for result in executor.map(run, ([case] for case in cases))
                for row in result
            ]
        if {row["case"]: row["ids"] for row in batch} != saved:
            raise ValueError("Latency replay differs from the frozen holdout ranking")
        rows.extend(
            {
                "case": row["case"],
                "mode": winner,
                "latency_ms": row["latency_ms"],
                "concurrency": concurrency,
            }
            for row in batch
        )
        print(
            f"Concurrency {concurrency}: p95 {percentile([r['latency_ms'] for r in batch], 0.95):.1f} ms",
            flush=True,
        )
    (output / "latency.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("simulated", "holdout", "latency"))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    report = args.output_dir / f"{args.stage}.json"
    if report.exists() or (
        args.stage == "latency" and report.with_suffix(".jsonl").exists()
    ):
        raise SystemExit("This run already has a report")
    _, _, _, entry, simulated = load_cases(ROOT, "simulated")
    config = load_tenant_config("wix").retrieval.model_copy(update={"answer_mode": "hybrid"})
    spec = model_spec()
    with psycopg.connect(database_url()) as db:
        allowed, _ = wix_coverage(
            db,
            entry["revision"],
            entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
        )
    metadata = {
        "revision": entry["revision"],
        "embedding": spec,
        "settings": config.model_dump(),
    }
    if args.stage == "simulated":
        cases, modes = simulated, BASELINES + CANDIDATES
    else:
        selection = json.loads((args.output_dir / "simulated.json").read_bytes())
        if any(selection[key] != value for key, value in metadata.items()):
            raise ValueError("Holdout settings differ from simulated selection")
        cases, holdout_hash = load_locked(entry)
        metadata["holdout_sha256"] = holdout_hash
        modes = ("dense", selection["winner"])
    if args.stage == "latency":
        latency_replay(cases, config, allowed, args.output_dir, selection["winner"])
        return
    rows = evaluate(cases, modes, config, allowed)
    if model_spec() != spec:
        raise ValueError("Embedding model changed during evaluation")
    stats = summarize(rows, modes)
    if args.stage == "simulated":
        metadata["winner"] = max(
            CANDIDATES,
            key=lambda m: tuple(
                stats[m][k] for k in ("recall_at_5", "mrr", "ndcg_at_10")
            ),
        )
    result = {**metadata, "cases": len(cases), "scope_violations": 0, "metrics": stats}
    report.with_suffix(".jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
