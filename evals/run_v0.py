"""Answer a guest question locally or write private traces for a reviewed dataset."""

import argparse
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import psycopg
from bm25 import search_bm25
from nimbus_api.answers import ABSTAIN, generate_answer
from nimbus_api.config import database_url
from nimbus_api.dense import search_answer_evidence, search_dense_pages
from nimbus_api.guardrails import check_input
from nimbus_api.llm import ChatLLM
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import search_chunks, top_k_documents
from passage_selection import add_second_passages, select_excerpts
from run_retrieval import load_questions
from validate_real_datasets import read_jsonl, validate_datasets

ROOT = Path(__file__).resolve().parents[1]


def answer_guest(connection, llm, query, passages_per_page=1, ranker="or", excerpts=False):
    start = perf_counter()
    if not check_input(query).allowed:
        raise ValueError("Question rejected by input guardrails")
    query = mask_pii(query).text
    if ranker == "vector":
        search = search_answer_evidence if passages_per_page == 1 else search_dense_pages
        selected = search(connection, query, "guest")
    else:
        hits = (
            search_bm25(connection, query, "guest", 20)
            if ranker == "bm25"
            else search_chunks(connection, query, "guest", 20, query_mode="or")
        )
        selected = top_k_documents(hits, 5)
    if passages_per_page == 2:
        selected = add_second_passages(connection, query, selected)
    if excerpts:
        selected = select_excerpts(query, selected)
    return {
        **generate_answer(llm, query, selected),
        "passages_per_page": passages_per_page,
        "ranker": ranker,
        "excerpts": excerpts,
        "latency_ms": round((perf_counter() - start) * 1000),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--question")
    group.add_argument("--dataset", type=Path)
    group.add_argument(
        "--reviewed-suite", action="store_true", help="Run all assistant-reviewed guest questions"
    )
    parser.add_argument("--assistant-reviewed", action="store_true")
    parser.add_argument(
        "--excerpts", action="store_true", help="Select one excerpt per hit using BGE-M3"
    )
    parser.add_argument("--passages-per-page", type=int, choices=(1, 2), default=1)
    parser.add_argument("--ranker", choices=("or", "bm25", "vector"), default="or")
    args = parser.parse_args()
    llm = ChatLLM.from_env()
    with psycopg.connect(database_url(), autocommit=True) as connection:
        if args.question is not None:
            result = answer_guest(
                connection, llm, args.question, args.passages_per_page, args.ranker, args.excerpts
            )
            if result["citation_status"] not in {"valid_numbers", "abstained"}:
                print(f"Answer withheld: citation check failed ({result['citation_status']}).")
                return
            if result["citation_status"] == "abstained":
                print(ABSTAIN)
                return
            print(result["answer"])
            for source in result["sources"]:
                print(f"[{source['number']}] {source['source_url']}")
            return
        dataset = args.dataset or ROOT / "evals/datasets/retrieval_assistant.jsonl"
        if args.reviewed_suite:
            negatives = ROOT / "evals/datasets/unanswerable_assistant.jsonl"
            validate_datasets(dataset, negatives, assistant_reviewed=True)
            rows = read_jsonl(dataset) + read_jsonl(negatives)
        else:
            rows = load_questions(
                dataset, assistant_reviewed=args.dataset is None or args.assistant_reviewed
            )
        if any(row["persona"] != "guest" for row in rows):
            parser.error("v0 accepts guest questions only")
        folder = ROOT / "evals/traces"
        folder.mkdir(mode=0o700, exist_ok=True)
        run_id = uuid4().hex
        path = folder / f"{run_id}.jsonl"
        with path.open("x", encoding="utf-8") as stream:
            path.chmod(0o600)
            for row in rows:
                result = answer_guest(
                    connection,
                    llm,
                    row["query"],
                    args.passages_per_page,
                    args.ranker,
                    args.excerpts,
                )
                trace = {
                    "trace_id": f"{run_id}/{row['id']}",
                    "question_id": row["id"],
                    "label_status": row.get("label_status"),
                    **result,
                }
                stream.write(json.dumps(trace, ensure_ascii=False) + "\n")
                stream.flush()
        print(f"Wrote {len(rows)} traces to {path}")


if __name__ == "__main__":
    main()
