"""Local M5.5a experiment. Run from the repository root with PYTHONPATH=apps/api/src:evals."""

import hashlib
import json
from statistics import fmean
from time import perf_counter

import psycopg
from compare_wix_selection import percentile
from dotenv import load_dotenv
from nimbus_api import bm25_postings
from nimbus_api.access import can_see
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.dense import select_answer_evidence
from nimbus_api.hybrid import hybrid_inputs, promote_article_heads, rank_answer_articles
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import top_k_documents
from run_retrieval_v2 import ROOT, load_cases, score, wix_coverage
from verify_wix_holdout_v2 import load_locked
from wix_chunk_index import build

SPLIT = ROOT / "evals/datasets/wix/chunking"
REPORTS = ROOT / "evals/reports"
WORK = ROOT / "data/processed/m5-5a"
BASE = "baseline"
ARMS = ("a", "b", "c")


def split_cases():
    *_, entry, cases = load_cases(ROOT, "simulated")
    by_id = {case.row_id: case for case in cases}
    lock = json.loads((SPLIT / "lock.json").read_bytes())
    sets = {}
    for name in ("dev", "verify"):
        data = (SPLIT / f"{name}-ids.txt").read_bytes()
        ids = data.decode().splitlines()
        if (
            len(set(ids)) != 100
            or hashlib.sha256(data).hexdigest() != lock[f"{name}_ids_sha256"]
        ):
            raise ValueError("Split lock mismatch")
        sets[name] = [by_id.pop(key) for key in ids]
    if by_id or lock["seed"] != 55:
        raise ValueError("Unexpected simulated cohort")
    return entry, sets


def neighbors(db, primary):
    # Keep the two extra slots in the serving passage budget. Prefer the
    # highest ranked article, then the preceding passage before the next.
    selected = primary.copy()
    for hit in primary:
        rows = db.execute(
            """SELECT ordinal, content, heading FROM chunks
               WHERE tenant_id = 'wix' AND document_id = %s AND NOT flagged
                 AND ordinal IN (%s, %s) ORDER BY ordinal""",
            (hit["document_id"], hit["ordinal"] - 1, hit["ordinal"] + 1),
        )
        for ordinal, content, heading in rows:
            selected.append(
                {
                    "source_path": hit["source_path"],
                    "ordinal": ordinal,
                    "content": content,
                    "heading": heading,
                }
            )
            if len(selected) == len(primary) + 2:
                return selected
    return selected


def select(db, hits, arm, top_k):
    if arm in (BASE, "b"):
        return select_answer_evidence(hits, top_k)
    primary = top_k_documents(hits, top_k)
    if arm == "a":
        return primary
    return neighbors(db, primary)


def measure(db, cases, arms, settings, allowed):
    rows = []
    for case in cases:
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
        hits = promote_article_heads(fused, order, settings.top_k)
        shared = perf_counter() - start
        for hit in dense + lexical:
            scope = hit["classification"]
            if hit["source_path"] not in allowed or not can_see(
                "guest", scope["audience"], scope["region"]
            ):
                raise ValueError("Out of scope passage")
        for arm in arms:
            start = perf_counter()
            passages = select(db, hits, arm, settings.top_k)
            elapsed = (shared + perf_counter() - start) * 1000
            if (
                list(dict.fromkeys(p["source_path"] for p in passages))
                != order[: settings.top_k]
            ):
                raise ValueError("Selection changed the top articles")
            metrics = score(order, case.gold_ids)
            rows.append(
                {
                    "question_id": case.row_id,
                    "arm": arm,
                    "gold_ids": case.gold_ids,
                    "ranked_ids": order[:20],
                    "recall_at_5": metrics["recall_at_5"],
                    "mrr_at_20": metrics["mrr"],
                    "latency_ms": elapsed,
                    "passages": [[p["source_path"], p["ordinal"]] for p in passages],
                }
            )
    return rows


def summary(rows, arm):
    subset = [r for r in rows if r["arm"] == arm]
    return (
        fmean(r["recall_at_5"] for r in subset),
        fmean(r["mrr_at_20"] for r in subset),
        percentile([r["latency_ms"] for r in subset], 0.95),
    )


def baseline(db, sets, settings, allowed):
    WORK.mkdir(exist_ok=True)
    for name, cases in sets.items():
        path = WORK / f"{name}.json"
        if not path.exists():
            rows = measure(db, cases, [BASE], settings, allowed)
            path.write_text(json.dumps(rows))
        rows = json.loads(path.read_bytes())
        if [r["question_id"] for r in rows] != [c.row_id for c in cases]:
            raise ValueError("Baseline IDs mismatch")
        print(name, summary(rows, BASE), flush=True)


def dev_rank(rows, arm):
    recall, mrr, latency = summary(rows, arm)
    return recall, mrr, -latency


def experiment(db, copy, sets, settings, allowed, entry, serving, counts):
    results = {}
    arms = ARMS
    for name in ("dev", "verify", "expert", "holdout-v2"):
        if name == "expert":
            cases = load_cases(ROOT, "expert")[-1]
        elif name == "holdout-v2":
            cases, _ = load_locked(entry)
        else:
            cases = sets[name]
        if (
            len(cases)
            != {"dev": 100, "verify": 100, "expert": 200, "holdout-v2": 40}[name]
        ):
            raise ValueError("Unexpected set size")
        if any(set(case.gold_ids) - allowed for case in cases):
            raise ValueError("Unknown gold article")
        if name in sets:
            rows = json.loads((WORK / f"{name}.json").read_bytes())
        else:
            rows = measure(db, cases, [BASE], settings, allowed)
        rows += measure(copy, cases, arms, settings, allowed)
        if name == "dev":
            winner = max(ARMS, key=lambda arm: dev_rank(rows, arm))
            arms = (winner,)
            print("Dev winner:", winner, flush=True)
        results[name] = {
            arm: summary(rows, arm) for arm in dict.fromkeys(r["arm"] for r in rows)
        }
        print(name, results[name], flush=True)
        path = REPORTS / f"m5-5a-{name}.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    (WORK / "results.json").write_text(
        json.dumps({"winner": winner, "results": results, "serving": serving, "copy": counts})
    )


def main():
    load_dotenv(ROOT / ".env")
    entry, sets = split_cases()
    settings = load_tenant_config("wix").retrieval
    if (
        settings.answer_mode,
        settings.answer_max_tokens,
        settings.top_k,
        settings.answer_selection,
    ) != ("hybrid-article-score", 768, 5, "5+siblings"):
        raise ValueError("Serving configuration changed")
    with psycopg.connect(database_url()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        allowed, _ = wix_coverage(db, entry["revision"], 6221)
        if bm25_postings.lookup(db, "wix", "guest", 1) is None:
            raise ValueError("Serving postings unavailable")
        baseline(db, sets, settings, allowed)
        serving = db.execute(
            "SELECT count(*), count(*) FILTER (WHERE flagged) FROM chunks WHERE tenant_id='wix'"
        ).fetchone()
        with psycopg.connect(database_url()) as copy:
            ids, counts = build(copy, entry, WORK / "vectors.sqlite3")
            if ids != allowed:
                raise ValueError("Corpus mismatch")
            experiment(db, copy, sets, settings, allowed, entry, serving, counts)


if __name__ == "__main__":
    main()
