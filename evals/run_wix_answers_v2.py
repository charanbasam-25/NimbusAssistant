"""Benchmark Wix direct answer profiles and grade released answers locally."""

import argparse
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from statistics import fmean
from time import perf_counter

import psycopg
from dotenv import dotenv_values
from nimbus_api.answers import citation_references, generate_answer, public_answer
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.dense import (
    dense_candidates,
    model_spec,
    read_ollama,
    select_answer_evidence,
)
from nimbus_api.guardrails import check_input
from nimbus_api.hybrid import hybrid_candidates
from nimbus_api.llm import ChatLLM
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import top_k_documents
from run_judge_calibration import RUBRIC_VERSION, judge
from run_retrieval_v2 import ROOT, load_cases, score, wix_coverage

ANSWER_MODELS = ("gpt-4.1-mini-2025-04-14", "gpt-5.4-mini-2026-03-17", "gpt-5.4-2026-03-05")
ANSWER_MODEL = os.getenv("LLM_MODEL", ANSWER_MODELS[0])
if ANSWER_MODEL not in ANSWER_MODELS:
    ANSWER_MODEL = ANSWER_MODELS[0]
JUDGE_MODEL = "qwen2.5:7b"
LOCAL_URL = "http://127.0.0.1:11434/v1"
PERSONA = "R1"
TENANT = "wix"


def private_write(stream, row):
    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    stream.flush()


def read_rows(path):
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream]
    result = {row["question_id"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f"Repeated case IDs in {path.name}")
    return result


def private_append(path):
    return open(
        path,
        "a",
        encoding="utf-8",
        opener=lambda filename, flags: os.open(filename, flags, 0o600),
    )


def answer_case(case, *, model, credential, settings, profile="v1-direct-frozen"):
    query = mask_pii(case.question).text
    row = {
        "question_id": case.row_id,
        "gold_ids": list(case.gold_ids),
        "query": query,
        "candidate_ids": [],
        "selected_ids": [],
        "cited_ids": [],
        "usage": {},
    }
    gate = check_input(case.question)
    if not gate.allowed:
        return {**row, "status": "blocked", "detail": gate.reason}
    started = perf_counter()
    with psycopg.connect(database_url()) as db:
        if profile == "direct-tuned":
            retrieval = settings.retrieval
            candidates = hybrid_candidates(
                db,
                query,
                PERSONA,
                TENANT,
                retrieval.weights,
                depth=retrieval.hybrid_candidate_depth,
            )
            selected = select_answer_evidence(
                candidates,
                retrieval.top_k,
                selection=retrieval.answer_selection,
            )
        else:
            candidates = dense_candidates(db, query, PERSONA, TENANT)
            selected = select_answer_evidence(candidates, 5)
    retrieval_ms = round((perf_counter() - started) * 1000, 1)
    if profile == "direct-tuned":
        row["retrieval_ms"] = retrieval_ms
    row["candidate_ids"] = [
        item["source_path"] for item in top_k_documents(candidates, 20)
    ]
    row["selected_ids"] = list(dict.fromkeys(item["source_path"] for item in selected))
    llm = ChatLLM(model, "https://api.openai.com/v1", credential)
    try:
        raw = generate_answer(
            llm,
            query,
            selected,
            PERSONA,
            prompt=settings.prompts.answer,
            answer_prompt=settings.retrieval.answer_prompt,
            max_tokens=settings.retrieval.answer_max_tokens
            if profile == "direct-tuned"
            else None,
        )
    except RuntimeError as error:
        return {
            **row,
            "status": "generation_error",
            "detail": str(error),
            "usage": llm.usage,
            "latency_ms": round((perf_counter() - started) * 1000, 1),
        }
    released = public_answer(raw)
    references = citation_references(released["answer"])
    sources = raw["sources"]
    row["cited_ids"] = list(
        dict.fromkeys(
            item["source_path"] for item in sources if str(item["number"]) in references
        )
    )
    return {
        **row,
        "status": released["status"],
        "detail": raw["citation_status"],
        "usage": raw["usage"],
        "prompt_version": raw["prompt_version"],
        "latency_ms": round((perf_counter() - started) * 1000, 1),
        "answer": released["answer"],
        "passages": [
            {
                "number": item["number"],
                "text": item["content"],
                "source_path": item["source_path"],
            }
            for item in sources
        ],
    }


def judge_case(row, model, base_url=LOCAL_URL, timeout=120):
    verdict = {
        "question_id": row["question_id"],
        "judge_label": "not_applicable",
        "judge_usage": {},
    }
    if row["status"] != "answered":
        return verdict
    llm = ChatLLM(
        model,
        base_url,
        "",
        timeout=timeout,
        max_tokens=768,
        response_format={"type": "json_object"},
    )
    payload = {
        "question": row["query"],
        "answer": row["answer"],
        "passages": [
            {"number": item["number"], "text": item["text"]} for item in row["passages"]
        ],
    }
    try:
        label, reason = judge(llm, payload)
    except (ValueError, RuntimeError):
        label, reason = "invalid", "Local judge returned an unusable result"
    return {
        **verdict,
        "judge_label": label,
        "judge_reason": reason,
        "judge_usage": llm.usage,
    }


def public_case(row, verdict):
    gold = set(row["gold_ids"])
    candidate = gold.intersection(row["candidate_ids"])
    selected = gold.intersection(row["selected_ids"])
    cited = gold.intersection(row["cited_ids"])
    if row["status"] in {"blocked", "generation_error"}:
        triage = row["status"]
    elif not candidate:
        triage = "no_gold_in_candidates"
    elif not selected:
        triage = "no_gold_in_selected"
    elif row["status"] != "answered":
        triage = row["status"]
    elif not cited:
        triage = "no_gold_citation"
    elif verdict["judge_label"] != "pass":
        triage = "judge_" + verdict["judge_label"]
    else:
        triage = "gold_cited_and_judge_pass"
    result = {
        key: row[key]
        for key in (
            "question_id",
            "gold_ids",
            "candidate_ids",
            "selected_ids",
            "cited_ids",
            "status",
            "detail",
            "usage",
        )
    }
    for key in ("latency_ms", "retrieval_ms"):
        if key in row:
            result[key] = row[key]
    return {
        **result,
        **score(row["candidate_ids"], gold),
        "gold_selected": len(selected),
        "gold_cited": len(cited),
        "triage": triage,
        "judge_label": verdict["judge_label"],
        "judge_usage": verdict["judge_usage"],
    }


def summarize(rows):
    graded = [row for row in rows if row["judge_label"] in {"pass", "fail"}]
    return {
        "questions": len(rows),
        "answer_status": dict(Counter(row["status"] for row in rows)),
        "answer_details": dict(Counter(row["detail"] for row in rows)),
        "triage": dict(Counter(row["triage"] for row in rows)),
        "judge": dict(Counter(row["judge_label"] for row in rows)),
        "judge_scored": len(graded),
        "faithfulness_among_graded": (
            fmean(row["judge_label"] == "pass" for row in graded) if graded else None
        ),
        "answer_usage": dict(sum_counters(row["usage"] for row in rows)),
        "judge_usage": dict(sum_counters(row["judge_usage"] for row in rows)),
        "queries_with_any_gold_selected": sum(row["gold_selected"] > 0 for row in rows),
        "queries_with_any_gold_cited": sum(row["gold_cited"] > 0 for row in rows),
        "queries_with_all_gold_cited": sum(
            row["gold_cited"] == len(row["gold_ids"]) for row in rows
        ),
        "retrieval": {
            name: fmean(row[name] for row in rows)
            for name in ("recall_at_5", "mrr", "ndcg_at_10")
        },
    }


def sum_counters(groups):
    merged = Counter()
    for group in groups:
        merged.update(group)
    return merged


def collect(path, items, process, workers=1):
    saved = read_rows(path)
    pending = [item for item in items if item[0] not in saved]
    with (
        private_append(path) as stream,
        ThreadPoolExecutor(max_workers=workers) as pool,
    ):
        for number, row in enumerate(
            pool.map(process, [item[1] for item in pending]), 1
        ):
            private_write(stream, row)
            saved[row["question_id"]] = row
            if number % 20 == 0:
                print(f"{path.stem}: {number}/{len(pending)}", flush=True)
    return [saved[key] for key, _ in items]


def local_judge_spec(model, base_url=LOCAL_URL):
    tags = read_ollama(base_url.removesuffix("/v1") + "/api/tags", 10)["models"]
    for record in tags:
        if record["name"] == model:
            return {
                "model": model,
                "digest": record["digest"],
                "rubric": RUBRIC_VERSION,
            }
    raise ValueError(f"Missing local judge model {model}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--answer-env",
        type=Path,
        help="Read the existing OPENAI_API_KEY from this file",
    )
    parser.add_argument("--answer-model", choices=ANSWER_MODELS, default=ANSWER_MODEL)
    parser.add_argument("--judge-model", default=JUDGE_MODEL)
    parser.add_argument("--judge-port", choices=(11434, 11435), default=11434, type=int)
    parser.add_argument("--judge-workers", type=int, choices=range(1, 5), default=1)
    parser.add_argument(
        "--profile",
        choices=["v1-direct-frozen", "direct-tuned"],
        default="v1-direct-frozen",
    )
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 9))
    parser.add_argument("--limit", type=int, choices=range(1, 201), metavar="1–200")
    parser.add_argument("--stage", choices=["answer", "judge", "both"], default="both")
    parser.add_argument("--run-dir", type=Path)
    args = parser.parse_args()
    legacy_dir = ROOT / "evals/traces/wix-m19"
    if args.profile == "direct-tuned" and args.limit is not None:
        parser.error(
            "The final direct-tuned profile requires the full frozen expert set"
        )
    args.run_dir = args.run_dir or (
        legacy_dir
        if args.profile == "v1-direct-frozen"
        else ROOT / "evals/traces/wix-m117"
    )
    if (
        args.profile == "direct-tuned"
        and args.run_dir.resolve() == legacy_dir.resolve()
    ):
        parser.error("Use a separate checkpoint for direct-tuned")
    judge_url = f"http://127.0.0.1:{args.judge_port}/v1"
    settings = load_tenant_config(TENANT)
    _, filename, tier, entry, cases = load_cases(ROOT, "expert")
    cases = cases[: args.limit]
    args.run_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    embedder = model_spec()
    manifest = {
        "dataset": "Wix/WixQA",
        "revision": entry["revision"],
        "file": filename,
        "label_tier": tier,
        "tenant": TENANT,
        "persona": PERSONA,
        "answer_model": args.answer_model,
        "embedding_model": embedder,
        "judge": local_judge_spec(args.judge_model, judge_url),
    }
    if args.profile == "direct-tuned":
        # Reproduce the archived ranker independently of the Wix serving default.
        retrieval = settings.retrieval.model_copy(update={"answer_mode": "hybrid"})
        settings = settings.model_copy(update={"retrieval": retrieval})
        manifest.update(
            {
                "profile": args.profile,
                "retrieval_settings": settings.retrieval.model_dump(),
                "prompt": settings.prompts.answer,
                "answer_workers": args.workers,
                "judge_workers": args.judge_workers,
            }
        )
    metadata = args.run_dir / "run.json"
    if (
        metadata.exists()
        and json.loads(metadata.read_text(encoding="utf-8")) != manifest
    ):
        raise ValueError("Run configuration changed. Use a fresh run directory.")
    metadata.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    trace_path = args.run_dir / "answers.jsonl"
    items = [(case.row_id, case) for case in cases]
    if args.stage in {"both", "answer"}:
        with psycopg.connect(database_url()) as db:
            wix_coverage(
                db,
                entry["revision"],
                entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
            )
        credential = os.getenv("OPENAI_API_KEY") or (
            dotenv_values(args.answer_env).get("OPENAI_API_KEY")
            if args.answer_env
            else None
        )
        if not credential:
            raise ValueError("Set OPENAI_API_KEY or provide --answer-env")
        answers = collect(
            trace_path,
            items,
            partial(
                answer_case,
                model=args.answer_model,
                credential=credential,
                settings=settings,
                profile=args.profile,
            ),
            args.workers,
        )
        if model_spec() != embedder:
            raise ValueError("Embedding model changed during the run")
        print(json.dumps(dict(Counter(row["status"] for row in answers))), flush=True)
    if args.stage in {"both", "judge"}:
        saved = read_rows(trace_path)
        if not all(key in saved for key, _ in items):
            raise ValueError("Run answer generation for the full requested set first")
        answers = [saved[key] for key, _ in items]
        verdicts = collect(
            args.run_dir / "judge.jsonl",
            [(row["question_id"], row) for row in answers],
            partial(
                judge_case,
                model=args.judge_model,
                base_url=judge_url,
                timeout=360 if args.profile == "direct-tuned" else 120,
            ),
            args.judge_workers,
        )
        if local_judge_spec(args.judge_model, judge_url) != manifest["judge"]:
            raise ValueError("Local judge model changed during the run")
        rows = [
            public_case(row, verdict)
            for row, verdict in zip(answers, verdicts, strict=True)
        ]
        (args.run_dir / "per-question.jsonl").write_text(
            "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows),
            encoding="utf-8",
        )
        report = {**manifest, **summarize(rows), "judge_model": manifest["judge"]}
        (args.run_dir / "summary.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
