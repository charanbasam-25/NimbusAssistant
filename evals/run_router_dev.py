"""Replay the locked Wix development conversations through the router alone."""

import argparse
import json
import os
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import mean
from time import perf_counter

import yaml
from nimbus_api.agent.router import PROMPTS, route_query
from router_eval import RouterMeter, prompt_metadata, rewrite_accuracy, rewrite_checks
from run_ticket_tasks import (
    DEFAULT_PRICE_IN,
    DEFAULT_PRICE_OUT,
    latency_percentiles,
    model_endpoint,
    rate,
    token_cost,
)
from run_wix_answers_v2 import private_append, private_write, read_rows

FIXTURE = Path(__file__).parent / "datasets/wix/router/dev-multiturn-v1.yaml"


def load_cases(split):
    lock = json.loads(FIXTURE.with_suffix(".lock.json").read_text(encoding="utf-8"))
    data = FIXTURE.read_bytes()
    if sha256(data).hexdigest() != lock["sha256"]:
        raise ValueError("Router dev set differs from its SHA-256 lock")
    cases = yaml.safe_load(data)
    if (
        len(cases) != lock["cases"]
        or len({case["id"] for case in cases}) != len(cases)
        or Counter(case["split"] for case in cases) != lock["splits"]
    ):
        raise ValueError("Router dev set has duplicate IDs or unexpected split counts")
    return [case for case in cases if split == "all" or case["split"] == split], lock


def check_turn(expected, row):
    checks = {}
    if "intent" in expected:
        checks["intent"] = row["intent"] in expected["intent"]
    if "clarify" in expected:
        checks["clarify"] = row["needs_clarification"] == expected["clarify"]
    checks.update(rewrite_checks(expected, row.get("standalone_query")))
    return checks


def replay_case(case, client, version):
    history, turns = [], []
    for number, turn in enumerate(case["turns"], 1):
        meter = RouterMeter(client)
        started = perf_counter()
        decision = route_query(meter, turn["say"], history, product_name="Wix", version=version)
        latency = perf_counter() - started
        usage = {
            "input_tokens": meter.input_tokens if meter.split_usage_complete else None,
            "output_tokens": meter.output_tokens if meter.split_usage_complete else None,
        }
        row = {
            "turn": number,
            "router_intent": decision.intent,
            "intent": "needs_clarification" if decision.needs_clarification else decision.intent,
            "needs_clarification": decision.needs_clarification,
            "clarification_question": decision.clarification_question,
            "standalone_query": decision.standalone_query,
            "latency": latency,
            "tokens": meter.tokens,
            **usage,
            "reasoning_tokens": client.usage.get("reasoning_tokens", 0) if meter.steps else 0,
            "cost": token_cost(usage, DEFAULT_PRICE_IN, DEFAULT_PRICE_OUT),
        }
        row["checks"] = check_turn(turn, row)
        row["passed"] = all(row["checks"].values()) if row["checks"] else None
        turns.append(row)
        history.append({"role": "user", "content": turn["say"]})
        if decision.needs_clarification:
            history.append({"role": "assistant", "content": decision.clarification_question})
    return {"question_id": case["id"], "kind": case["kind"], "split": case["split"], "turns": turns}


def accuracy(turns):
    labelled = [turn for turn in turns if turn["checks"]]

    def score(key):
        return rate([turn["checks"][key] for turn in labelled if key in turn["checks"]])

    return {
        "labelled_turns": len(labelled),
        "pass_rate": rate([all(turn["checks"].values()) for turn in labelled]),
        "intent_accuracy": score("intent"),
        "clarify_accuracy": score("clarify"),
        "rewrite_accuracy": rewrite_accuracy(labelled),
    }


def summarize(records):
    turns = [turn for record in records for turn in record["turns"]]
    costs = [turn["cost"] for turn in turns if turn["cost"] is not None]

    def grouped(key):
        return {
            value: accuracy(
                [turn for record in records if record[key] == value for turn in record["turns"]]
            )
            for value in sorted({record[key] for record in records})
        }

    return {
        "conversations": len(records),
        "turns": len(turns),
        **accuracy(turns),
        "by_kind": grouped("kind"),
        "by_split": grouped("split"),
        **latency_percentiles(turns),
        "mean_cost": mean(costs) if costs else None,
        "total_cost": sum(costs) if len(costs) == len(turns) else None,
        "turns_with_cost": len(costs),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", choices=PROMPTS, default="v1")
    parser.add_argument("--split", choices=("examples", "tune", "all"), default="tune")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--allow-hosted", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    cases, lock = load_cases(args.split)
    client, metadata = model_endpoint(parser, args.allow_hosted)
    metadata["model"] = os.getenv("ROUTER_MODEL") or client.model
    metadata["reasoning_effort"] = os.getenv("ROUTER_REASONING_EFFORT") or os.getenv(
        "LLM_REASONING_EFFORT", "none"
    )
    metadata.update(
        prompt_metadata(args.prompt), fixture_sha256=lock["sha256"], selected_split=args.split
    )
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / "results.jsonl"
    if path.exists() and not args.resume:
        parser.error("Use --resume or a fresh output directory")
    saved = read_rows(path)
    if any(any(row.get(key) != value for key, value in metadata.items()) for row in saved.values()):
        parser.error("Resume requires the same prompt, split, fixture, model and endpoint")
    with private_append(path) as stream:
        for case in cases:
            if case["id"] in saved:
                continue
            row = replay_case(case, client, args.prompt)
            row.update(metadata)
            private_write(stream, row)
            saved[case["id"]] = row
    summary = {**summarize(list(saved.values())), **metadata}
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
