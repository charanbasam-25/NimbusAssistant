"""Run the PostgreSQL full-text retrieval baseline against labeled JSONL questions."""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, quantiles
from time import perf_counter
from typing import Any

import psycopg
from bm25 import search_bm25
from nimbus_api.config import database_url
from nimbus_api.dense import (
    ANSWER_PAGES,
    CANDIDATE_LIMIT,
    model_spec,
    search_vector,
    select_answer_evidence,
)
from nimbus_api.llm import ChatLLM
from nimbus_api.retrieval import PERSONA_ACCESS, search_chunks, top_k_documents
from rerank import PassageReranker, rerank

ROOT = Path(__file__).resolve().parents[1]
MAX_CANDIDATE_CHUNKS = CANDIDATE_LIMIT


def load_questions(path: Path, *, assistant_reviewed: bool = False) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for line_number, raw_line in enumerate(path.read_text().splitlines(), start=1):
        if not raw_line.strip():
            continue
        try:
            item = json.loads(raw_line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{line_number}: invalid JSON: {error}") from error
        if not isinstance(item, dict):
            raise TypeError(f"{path}:{line_number}: each question must be a JSON object")

        required = {
            "id",
            "query",
            "relevant_source_paths",
            "persona",
            "slice",
            "provenance",
        }
        missing = required - item.keys()
        if missing:
            raise ValueError(f"{path}:{line_number}: missing fields: {sorted(missing)}")
        optional = {
            "notes",
            "expected_code_sources",
            "source_url",
            "license",
            "label_status",
            "reason",
        }
        unknown = item.keys() - required - optional
        if unknown:
            raise ValueError(f"{path}:{line_number}: unknown fields: {sorted(unknown)}")
        if not isinstance(item["id"], str) or not item["id"].strip():
            raise ValueError(f"{path}:{line_number}: id must be a non-empty string")
        if not isinstance(item["query"], str) or len(item["query"].strip()) < 3:
            raise ValueError(f"{path}:{line_number}: query must contain at least 3 characters")
        if not isinstance(item["persona"], str) or item["persona"] not in PERSONA_ACCESS:
            raise ValueError(f"{path}:{line_number}: persona must be guest, R1, or R2")
        if not isinstance(item["slice"], str) or item["slice"] not in {"general", "short_query"}:
            raise ValueError(f"{path}:{line_number}: unsupported slice {item['slice']!r}")
        if not isinstance(item["provenance"], str) or item["provenance"] not in {
            "real",
            "synthetic",
        }:
            raise ValueError(f"{path}:{line_number}: provenance must be real or synthetic")
        if item["provenance"] == "real":
            missing_real = {"source_url", "license", "label_status"} - item.keys()
            if missing_real:
                raise ValueError(
                    f"{path}:{line_number}: real questions need fields: {sorted(missing_real)}"
                )
            expected = "assistant_reviewed" if assistant_reviewed else "confirmed"
            if item["label_status"] != expected:
                raise ValueError(
                    f"{path}:{line_number}: real question label_status must be {expected}"
                )
        if "reason" in item and not isinstance(item["reason"], str):
            raise ValueError(f"{path}:{line_number}: reason must be a string")
        if not isinstance(item["relevant_source_paths"], list) or not item["relevant_source_paths"]:
            raise ValueError(f"{path}:{line_number}: relevant_source_paths must be non-empty")
        if not all(
            isinstance(source_path, str) and source_path
            for source_path in item["relevant_source_paths"]
        ):
            raise ValueError(f"{path}:{line_number}: source paths must be non-empty strings")
        if len(set(item["relevant_source_paths"])) != len(item["relevant_source_paths"]):
            raise ValueError(f"{path}:{line_number}: relevant source paths must be unique")
        if "expected_code_sources" in item:
            expected_code_sources = item["expected_code_sources"]
            if not isinstance(expected_code_sources, list) or not expected_code_sources:
                raise ValueError(
                    f"{path}:{line_number}: expected_code_sources must be a non-empty list"
                )
            if not all(isinstance(source, str) and source for source in expected_code_sources):
                raise ValueError(
                    f"{path}:{line_number}: expected code source paths must be non-empty strings"
                )
            if len(set(expected_code_sources)) != len(expected_code_sources):
                raise ValueError(f"{path}:{line_number}: expected code source paths must be unique")
        if item["id"] in seen_ids:
            raise ValueError(f"{path}:{line_number}: duplicate id {item['id']!r}")
        seen_ids.add(item["id"])
        questions.append(item)

    if not questions:
        raise ValueError(f"No evaluation questions found in {path}")
    return questions


def retrieve_keyword_baseline(
    connection: psycopg.Connection[Any],
    question: dict[str, Any],
    limit: int,
    query_mode: str = "and",
) -> list[dict[str, Any]]:
    if query_mode == "bm25":
        return search_bm25(connection, question["query"], question["persona"], limit)
    # Reuse production search so the evaluation measures the same retrieval logic.
    return search_chunks(
        connection, question["query"], question["persona"], limit, query_mode=query_mode
    )


def fuse_chunks(vector_hits, keyword_hits, limit):
    """Equal-weight reciprocal rank fusion, with vector order breaking ties."""
    scores = defaultdict(float)
    chunks = {}
    for hits in (vector_hits, keyword_hits):
        for rank, hit in enumerate(hits, 1):
            cid = hit["chunk_id"]
            scores[cid] += 1 / (60 + rank)
            chunks.setdefault(cid, hit)
    return [
        {**chunks[cid], "score": scores[cid]}
        for cid in sorted(chunks, key=scores.__getitem__, reverse=True)[:limit]
    ]


def retrieve_candidates(connection, question, limit, mode, spec=None):
    if mode in {"vector", "hybrid", "rewrite"}:
        hits = search_vector(connection, question, limit, spec)
        if mode == "hybrid":
            lexical = retrieve_keyword_baseline(connection, question, limit, "bm25")
            return fuse_chunks(hits, lexical, limit)
        return hits
    return retrieve_keyword_baseline(connection, question, limit, mode)


def rank_candidates(connection, question, limit, mode, spec, scorer):
    candidates = retrieve_candidates(connection, question, limit, mode, spec)
    if scorer is None:
        return candidates, candidates, 0.0
    start = perf_counter()
    ranked = rerank(question["query"], candidates, scorer)
    return candidates, ranked, (perf_counter() - start) * 1000


def gold_page_ranks(passages, paths):
    order = [hit["source_path"] for hit in top_k_documents(passages, len(passages))]
    return {path: order.index(path) + 1 if path in order else None for path in paths}


def score_code_retrieval(
    passages: list[dict[str, Any]], expected_code_sources: list[str], k: int
) -> float:
    """Return 1 when a top-k passage contains one of the expected code files."""
    top_content = "\n".join(str(passage["content"]) for passage in passages[:k])
    return float(
        any(
            f"[Example source: {source_path}]" in top_content
            for source_path in expected_code_sources
        )
    )


def score_retrieval(retrieved: list[str], relevant: set[str], k: int) -> dict[str, float]:
    top_k = retrieved[:k]
    hits = [1 if source_path in relevant else 0 for source_path in top_k]
    recall = sum(hits) / len(relevant)
    reciprocal_rank = next((1.0 / rank for rank, hit in enumerate(hits, start=1) if hit), 0.0)
    dcg = sum(hit / math.log2(rank + 1) for rank, hit in enumerate(hits, 1))
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return {"recall": recall, "ndcg": dcg / idcg if idcg else 0.0, "mrr": reciprocal_rank}


def aggregate(rows: list[dict[str, Any]]) -> dict[str, float | int]:
    if not rows:
        return {"questions": 0, "recall_at_k": 0.0, "ndcg_at_k": 0.0, "mrr": 0.0}
    return {
        "questions": len(rows),
        "recall_at_k": mean(row["metrics"]["recall"] for row in rows),
        "ndcg_at_k": mean(row["metrics"]["ndcg"] for row in rows),
        "mrr": mean(row["metrics"]["mrr"] for row in rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument(
        "--candidates",
        type=int,
        default=MAX_CANDIDATE_CHUNKS,
        help="maximum ranked chunks to consider before collapsing to distinct pages (k to 20)",
    )
    parser.add_argument(
        "--query-mode",
        choices=("and", "or", "bm25", "vector", "hybrid", "rewrite"),
        default="and",
        help="select the keyword, BM25, or dense vector retrieval benchmark",
    )
    parser.add_argument("--assistant-reviewed", action="store_true")
    parser.add_argument(
        "--rerank",
        action="store_true",
        help="Reorder access-scoped candidates with a pinned cross-encoder",
    )
    args = parser.parse_args()
    if args.k < 1:
        parser.error("--k must be at least 1")
    if not args.k <= args.candidates <= MAX_CANDIDATE_CHUNKS:
        parser.error(f"--candidates must be between --k and {MAX_CANDIDATE_CHUNKS}")

    serving_context = (
        args.query_mode == "vector"
        and not args.rerank
        and args.k == ANSWER_PAGES
        and args.candidates == CANDIDATE_LIMIT
    )
    questions = load_questions(args.dataset, assistant_reviewed=args.assistant_reviewed)
    scorer = PassageReranker() if args.rerank else None
    results = []
    spec = model_spec() if args.query_mode in {"vector", "hybrid", "rewrite"} else None
    rewriter = (
        ChatLLM("llama3.2:latest", "http://127.0.0.1:11434/v1", "")
        if args.query_mode == "rewrite"
        else None
    )
    with psycopg.connect(database_url()) as connection:
        for question in questions:
            search_question = question
            if rewriter:
                rewrite = rewriter.chat(
                    [
                        {
                            "role": "system",
                            "content": "Rewrite the question as a short React documentation search query. Include concrete programming operations or API names when useful. Return only the query.",
                        },
                        {"role": "user", "content": question["query"]},
                    ]
                )
                search_question = {**question, "query": rewrite}
            candidates, passages, latency = rank_candidates(
                connection, search_question, args.candidates, args.query_mode, spec, scorer
            )
            # Rank source pages by their best chunk, so one verbose page cannot
            # consume several of the evaluation's top-k relevance slots.
            top_documents = top_k_documents(passages, args.k)
            retrieved = [passage["source_path"] for passage in top_documents]
            metrics = score_retrieval(
                retrieved,
                set(question["relevant_source_paths"]),
                args.k,
            )
            result = {
                "id": question["id"],
                "provenance": question["provenance"],
                "slice": question["slice"],
                "retrieved_source_paths": retrieved,
                "candidate_chunks": len(passages),
                "metrics": metrics,
                "gold_page_ranks_before": gold_page_ranks(
                    candidates, question["relevant_source_paths"]
                ),
                "gold_page_ranks_after": gold_page_ranks(
                    passages, question["relevant_source_paths"]
                ),
                "rerank_ms": latency,
            }
            if serving_context:
                evidence = select_answer_evidence(passages)
                result["answer_evidence"] = [
                    {"chunk_id": hit["chunk_id"], "source_path": hit["source_path"]}
                    for hit in evidence
                ]
                if "expected_code_sources" in question:
                    result["code_hit_in_answer"] = score_code_retrieval(
                        evidence, question["expected_code_sources"], len(evidence)
                    )
            if "expected_code_sources" in question:
                result["expected_code_sources"] = question["expected_code_sources"]
                result["code_hit_at_k"] = score_code_retrieval(
                    top_documents, question["expected_code_sources"], args.k
                )
            if rewriter:
                result["rewrite"] = rewrite
            results.append(result)

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for result in results:
        grouped["overall"].append(result)
        grouped[f"provenance:{result['provenance']}"].append(result)
        grouped[f"slice:{result['slice']}"].append(result)

    report = {
        "baseline": "bm25_heading"
        if args.query_mode == "bm25"
        else f"postgresql_full_text_ts_rank_cd_{args.query_mode}",
        "query_mode": args.query_mode,
        "k": args.k,
        "candidate_chunks": args.candidates,
        "dataset": str(args.dataset),
        "summary": {key: aggregate(rows) for key, rows in sorted(grouped.items())},
        "results": results,
    }
    if scorer:
        times = [r["rerank_ms"] for r in results]
        report["reranker"] = scorer.metadata()
        report["rerank_latency_ms"] = {
            "p50": median(times),
            "p95": quantiles(times, n=100, method="inclusive")[94] if len(times) > 1 else times[0],
        }
    if args.assistant_reviewed:
        report["label_status"] = "assistant_reviewed"
    if spec:
        report.update(baseline="bge_m3_dense_cosine", embedding_spec=spec)
    if args.query_mode == "hybrid":
        report.update(
            baseline="bge_m3_bm25_rrf", rrf_constant=60, candidates_per_ranker=args.candidates
        )
    if rewriter:
        report.update(baseline="bge_m3_rewritten_query", rewrite_model=rewriter.model)
    code_rows = [result for result in results if "code_hit_at_k" in result]
    if code_rows:
        report["code_example_summary"] = {
            "questions": len(code_rows),
            "hit_at_k": mean(result["code_hit_at_k"] for result in code_rows),
        }
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n")
    print(rendered)


if __name__ == "__main__":
    main()
