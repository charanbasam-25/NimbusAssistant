"""Replay the frozen Wix router cohorts and preserve every verdict."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter

from build_wix_router_labels import EXPERT, LOCK, MANUAL, sha256
from nimbus_api.agent.router import PROMPTS, ROUTER_RESPONSE_FORMAT, route_query
from nimbus_api.llm import ChatLLM
from router_eval import prompt_metadata
from run_ticket_tasks import endpoint_host


def load_locked():
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if (
        sha256(EXPERT) != lock["expert_sha256"]
        or sha256(MANUAL) != lock["manual_sha256"]
    ):
        raise ValueError("Router labels differ from the frozen manifest")
    expert = [
        json.loads(line) for line in EXPERT.read_text(encoding="utf-8").splitlines()
    ]
    manual = [
        json.loads(line) for line in MANUAL.read_text(encoding="utf-8").splitlines()
    ]
    if len(expert) != lock["expert_rows"] or len(manual) != lock["manual_rows"]:
        raise ValueError("Router label counts differ from the frozen manifest")
    return lock, expert, manual


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[int((len(ordered) - 1) * fraction)]


def summarize(rows):
    result = {}
    for cohort in ("expert", "manual"):
        subset = [row for row in rows if row["cohort"] == cohort]
        valid = [row for row in subset if row["predicted_intent"] is not None]
        aligned = sum(row["aligned"] for row in subset)
        latencies = [row["latency_ms"] for row in subset]
        item = {
            "total": len(subset),
            "valid": len(valid),
            "invalid": len(subset) - len(valid),
            "aligned": aligned,
            "alignment": aligned / len(subset) if subset else None,
            "p50_ms": median(latencies) if latencies else None,
            "p95_ms": percentile(latencies, 0.95),
        }
        if cohort == "manual":
            item["clarification_correct"] = sum(
                row["clarification_correct"] for row in subset
            )
            item["by_intent"] = {
                intent: {
                    "total": sum(row["gold_intent"] == intent for row in subset),
                    "correct": sum(
                        row["gold_intent"] == intent and row["aligned"]
                        for row in subset
                    ),
                }
                for intent in ("ticket_status", "create_ticket", "out_of_scope")
            }
        result[cohort] = item
    return result


def run(args):
    host = endpoint_host(args.base_url, args.allow_hosted)
    lock, expert, manual = load_locked()
    cases = [("expert", row) for row in expert] + [("manual", row) for row in manual]
    if args.cohort != "all":
        cases = [(name, row) for name, row in cases if name == args.cohort]
    if args.limit:
        cases = cases[: args.limit]
    metadata = {
        "model": args.model,
        "model_id": args.model_id,
        "base_url_host": host,
        "allow_hosted": args.allow_hosted,
        **prompt_metadata(args.router_prompt),
        "dataset_revision": lock["revision"],
        "expert_sha256": lock["expert_sha256"],
        "manual_sha256": lock["manual_sha256"],
        "cohort": args.cohort,
        "limit": args.limit,
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    run_path = args.output_dir / "run.json"
    rows_path = args.output_dir / "cases.jsonl"
    if run_path.exists():
        if json.loads(run_path.read_text(encoding="utf-8")) != metadata:
            raise ValueError(
                "Cannot resume a router run with changed model, prompt, or labels"
            )
    else:
        if rows_path.exists():
            raise ValueError("Router cases exist without run metadata")
        run_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    rows = (
        [
            json.loads(line)
            for line in rows_path.read_text(encoding="utf-8").splitlines()
        ]
        if rows_path.exists()
        else []
    )
    if [row["id"] for row in rows] != [case["id"] for _, case in cases[: len(rows)]]:
        raise ValueError("Router checkpoint is not a prefix of the frozen cases")
    llm = ChatLLM(
        args.model,
        args.base_url,
        os.getenv("ROUTER_API_KEY", ""),
        timeout=120,
        max_tokens=256,
        response_format=ROUTER_RESPONSE_FORMAT,
    )
    for cohort, case in cases[len(rows) :]:
        started = perf_counter()
        try:
            decision = route_query(llm, case["query"], version=args.router_prompt)
            predicted = decision.intent
            clarify = decision.needs_clarification
            error = None
        except ValueError as exc:
            predicted, clarify, error = None, None, type(exc).__name__
        if cohort == "manual":
            aligned = predicted == case["intent"]
            gold_intent = case["intent"]
            clarification_correct = clarify == case["needs_clarification"]
        else:
            aligned = predicted in case["compatible_intents"]
            gold_intent = None
            clarification_correct = None
        row = {
            "id": case["id"],
            "cohort": cohort,
            "prompt_version": metadata["prompt_version"],
            "prompt_sha256": metadata["prompt_sha256"],
            "gold_intent": gold_intent,
            "source_article_types": case.get("source_article_types"),
            "compatible_intents": case.get("compatible_intents"),
            "predicted_intent": predicted,
            "predicted_clarification": clarify,
            "clarification_correct": clarification_correct,
            "aligned": aligned,
            "error": error,
            "latency_ms": round((perf_counter() - started) * 1000, 1),
        }
        with rows_path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(row) + "\n")
        rows.append(row)
        if len(rows) % 25 == 0 or len(rows) == len(cases):
            print(f"{len(rows)}/{len(cases)} router cases", flush=True)
    result = {
        **metadata,
        "metrics": summarize(rows),
        "predicted": dict(Counter(row["predicted_intent"] for row in rows)),
    }
    (args.output_dir / "summary.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result["metrics"], indent=2), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", choices=("expert", "manual", "all"), default="all")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--model", default=os.getenv("ROUTER_MODEL") or "qwen2.5:7b")
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--router-prompt", choices=PROMPTS, default="v1")
    parser.add_argument("--allow-hosted", action="store_true")
    parser.add_argument(
        "--base-url", default=os.getenv("ROUTER_BASE_URL", "http://127.0.0.1:11434/v1")
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.limit < 0:
        parser.error("--limit cannot be negative")
    try:
        run(args)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
