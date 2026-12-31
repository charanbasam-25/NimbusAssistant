"""Recompute the serving headline from saved rows without running inference."""

import json
from pathlib import Path
from statistics import fmean

from run_agent_vs_direct import summarize
from run_claim_audit import metrics
from run_retrieval_v2 import score
from run_router_dev import accuracy
from validate_real_datasets import read_jsonl

REPORTS = Path(__file__).resolve().parent / "reports"


def citations(rows, *, holdout):
    summary = summarize(rows, "agentic")
    count = sum(bool(row["gold_ids"]) for row in rows)
    result = {"any_gold_cited": round(summary["any_gold_cited"] * count), "with_gold": count}
    if holdout:
        declines = {f"WXR-{number:02d}" for number in range(13, 17)}
        count = sum(row["id"] in declines for row in rows)
        result.update(
            correct_declines=round(summary["decline_correctness_wxr_13_16"] * count),
            decline_cases=count,
        )
    else:
        result["p95_seconds"] = round(summary["p95_latency_ms"] / 1000, 2)
    return result


def router(rows):
    stats = accuracy([turn for row in rows for turn in row["turns"]])
    count = stats["labelled_turns"]
    return {"passed": round(stats["pass_rate"] * count), "labelled_turns": count}


def claims(rows):
    stats = metrics(rows)
    return {"unsupported_answers": stats["answers_with_unsupported"], "judged": stats["judged"]}


def retrieval(rows):
    baseline = [row for row in rows if row["arm"] == "baseline"]
    recalls = [score(row["ranked_ids"], row["gold_ids"])["recall_at_5"] for row in baseline]
    return {"arm": "baseline", "recall_at_5_percent": round(100 * fmean(recalls), 2)}


def tasks(rows, writes):
    return {
        "passed": sum(row["passed"] for row in rows),
        "cases": len(rows),
        writes: sum(row[writes] for row in rows),
    }


def verify_models(models, sources):
    answer = models["answers_research_tickets"]
    router_model = models["router"]
    for name in ("tickets", "multi_turn"):
        if any(row["model"] != answer["model"] for row in read_jsonl(sources[name])):
            raise ValueError(f"{name}: unexpected answer model")
    for row in read_jsonl(sources["router_dev"]):
        if (row["model"], row["reasoning_effort"]) != (
            router_model["model"],
            router_model["effort"],
        ):
            raise ValueError("router_dev: unexpected model or effort")
    expected = {(role["model"], role["effort"]) for role in (answer, router_model)}
    for name in ("expert", "holdout_v2", "multi_turn"):
        usage = read_jsonl(sources[name].with_name("usage.jsonl"))
        if {(row["model"], row["effort"]) for row in usage} != expected:
            raise ValueError(f"{name}: unexpected usage models or efforts")


def check(path=REPORTS / "headline.json"):
    headline = json.loads(path.read_text(encoding="utf-8"))
    checks = {
        "expert": lambda rows: citations(rows, holdout=False),
        "holdout_v2": lambda rows: citations(rows, holdout=True),
        "tickets": lambda rows: tasks(rows, "unapproved_writes"),
        "multi_turn": lambda rows: tasks(rows, "writes"),
        "router_dev": router,
        "claim_audit": claims,
        "retrieval_dev": retrieval,
        "retrieval_verify": retrieval,
    }
    if headline.keys() != checks.keys() | {"models"}:
        raise ValueError("Unexpected or missing headline sections")
    sources = {}
    for name, compute in checks.items():
        expected = headline[name].copy()
        source = Path(expected.pop("rows"))
        if source.suffix != ".jsonl" or source.is_absolute() or ".." in source.parts:
            raise ValueError(f"{name}: expected a result JSONL under reports")
        sources[name] = path.parent / source
        actual = compute(read_jsonl(sources[name]))
        if actual != expected:
            raise ValueError(f"{name}: expected {expected}, computed {actual}")
        print(f"{name}: OK {actual}")
    verify_models(headline["models"], sources)


if __name__ == "__main__":
    try:
        check()
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"Headline check failed: {error}") from error
