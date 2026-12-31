"""Audit cited claims from private answer traces and publish verdicts only."""

import argparse
import csv
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api/src"))

from nimbus_api.answers import citation_references
from nimbus_api.llm import ChatLLM
from nimbus_api.pii import mask_pii
from run_judge_calibration import CLAIM_FORMAT, QUOTED_MEANING_AUDIT, split
from validate_real_datasets import read_jsonl

DEFAULT_MODEL = "gpt-4o-2024-11-20"
# USD per million uncached input, cached input and output tokens.
RATES = {
    "gpt-4o-2024-11-20": (2.50, 1.25, 10.00),
    "gpt-5.4-2026-03-05": (2.50, 0.25, 15.00),
}


def load_cases(path):
    cases = {}
    for row in read_jsonl(path):
        if "case_id" in row and "evidence" in row:
            # The locked Wix holdout trace predates --save-passages.
            row = {
                "id": row["case_id"],
                "question": row["query"],
                "answer": row["answer"],
                "status": row["status"],
                "passages": [
                    {"number": p["number"], "content": mask_pii(p["text"]).text}
                    for p in row["evidence"]
                ],
            }
        if row["id"] in cases:
            raise ValueError("Duplicate case ID. Audit one mode per file.")
        cases[row["id"]] = row
    return cases


def cited_passages(case):
    passages = case["passages"]
    if "cited_article_ids" in case:
        references = set(case["cited_article_ids"])
        cited = [p for p in passages if p.get("article_id") in references]
        found = {p["article_id"] for p in cited}
    else:
        references = citation_references(case["answer"])
        cited = [p for p in passages if str(p["number"]) in references]
        found = {str(p["number"]) for p in cited}
    if not references or found != references:
        raise ValueError("Missing citation evidence")
    return [{"number": p["number"], "text": p["content"]} for p in cited]


def parse_claims(raw, passages):
    verdict = json.loads(raw)
    if not isinstance(verdict, dict) or set(verdict) != {"claims"}:
        raise ValueError("Invalid verdict")
    claims = verdict["claims"]
    if not isinstance(claims, list) or not claims:
        raise ValueError("Empty claims")
    for claim in claims:
        if not isinstance(claim, dict) or set(claim) != {"claim", "status", "reason"}:
            raise ValueError("Invalid claim")
        if claim["status"] not in ("supported", "unsupported"):
            raise ValueError("Invalid status")
        for key in ("claim", "reason"):
            value = claim[key]
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Invalid claim text")
            # A judge can echo a whole passage even with a strict response schema.
            for passage in passages:
                text = passage["text"].strip()
                if text:
                    value = value.replace(text, "[passage omitted]")
            claim[key] = mask_pii(value).text
    return claims


def audit_case(case, judge_factory):
    result = {
        "id": case["id"],
        "split": split(case["id"]),
        "status": case["status"],
        "claims": [],
        "n_claims": 0,
        "n_unsupported": 0,
        "judge_usage": {},
    }
    if case["status"] != "answered":
        return result
    result["status"] = "invalid"
    try:
        passages = cited_passages(case)
    except (KeyError, TypeError, ValueError):
        return {**result, "error": "missing citation evidence"}
    payload = {"question": case["question"], "answer": case["answer"], "passages": passages}
    judge = None
    try:
        judge = judge_factory()
        options = {"span_name": "llm.judge"} if isinstance(judge, ChatLLM) else {}
        raw = judge.chat(
            [
                {"role": "system", "content": QUOTED_MEANING_AUDIT},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            **options,
        )
    except Exception:  # noqa: BLE001 — Record invalid verdicts without exposing private evidence.
        result["error"] = "judge call failed"
    else:
        try:
            if getattr(judge, "finish_reason", None) not in (None, "stop"):
                raise ValueError("Incomplete verdict")
            claims = parse_claims(raw, passages)
        except (TypeError, ValueError):
            result["error"] = "invalid verdict"
        else:
            result.update(
                status="judged",
                claims=claims,
                n_claims=len(claims),
                n_unsupported=sum(c["status"] == "unsupported" for c in claims),
            )
    usage = getattr(judge, "usage", {}) or {}
    result["judge_usage"] = {
        key: usage[key]
        for key in ("prompt_tokens", "cached_prompt_tokens", "completion_tokens", "total_tokens")
        if type(usage.get(key)) is int and usage[key] >= 0
    }
    return result


def metrics(rows):
    judged = [r for r in rows if r["status"] == "judged"]
    invalid = sum(r["status"] == "invalid" for r in rows)
    total = sum(r["n_claims"] for r in judged)
    unsupported = sum(r["n_unsupported"] for r in judged)
    failed = sum(r["n_unsupported"] > 0 for r in judged)
    return {
        "answered": len(judged) + invalid,
        "judged": len(judged),
        "invalid_verdicts": invalid,
        "total_claims": total,
        "unsupported_claims": unsupported,
        "claim_support_rate": (total - unsupported) / total if total else None,
        "answers_all_supported": len(judged) - failed,
        "answers_with_unsupported": failed,
    }


def agreement(rows, labels):
    compared = []
    for row in rows:
        if row["status"] != "judged" or row["id"] not in labels:
            continue
        verdict = "FAIL" if row["n_unsupported"] else "PASS"
        compared.append({"id": row["id"], "owner": labels[row["id"]], "judge": verdict})
    disagreements = [r for r in compared if r["owner"] != r["judge"]]
    matches = len(compared) - len(disagreements)
    missing = [r["id"] for r in rows if r["status"] == "judged" and r["id"] not in labels]
    return {
        "compared": len(compared),
        "matches": matches,
        "missing_labels": missing,
        "rate": matches / len(compared) if compared else None,
        "disagreements": disagreements,
    }


def summarize(rows, model, labels=None, rates=None):
    summary = {"model": model, **metrics(rows)}
    summary["by_split"] = {
        group: metrics([r for r in rows if r["split"] == group])
        for group in ("development", "test")
    }
    usage = {
        key: sum(r["judge_usage"].get(key, 0) for r in rows)
        for key in ("prompt_tokens", "cached_prompt_tokens", "completion_tokens")
    }
    prompt = usage["prompt_tokens"]
    cached = usage["cached_prompt_tokens"]
    completion = usage["completion_tokens"]
    usage["total_tokens"] = prompt + completion
    rates = rates or RATES.get(model)
    usage["cost_usd"] = None
    if rates:
        usage["usd_per_million"] = dict(zip(("input", "cached_input", "output"), rates))
        uncached_rate, cached_rate, output_rate = rates
        usage["cost_usd"] = round(
            ((prompt - cached) * uncached_rate + cached * cached_rate + completion * output_rate)
            / 1_000_000,
            8,
        )
    summary["judge_usage"] = usage
    summary["invalid_cases"] = [
        {"id": r["id"], "error": r["error"]} for r in rows if r["status"] == "invalid"
    ]
    summary["unsupported"] = [
        {"id": r["id"], **c} for r in rows for c in r["claims"] if c["status"] == "unsupported"
    ]
    if labels is not None:
        summary["agreement"] = agreement(rows, labels)
    return summary


def render(summary):
    lines = [
        "# Claim faithfulness audit",
        "",
        f"Judge model {summary['model']}",
        "",
        "| Split | Answered | Judged | Invalid | Claims | Supported | All supported | Any unsupported |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, group in [("Overall", summary), *summary["by_split"].items()]:
        rate = group["claim_support_rate"]
        support = f"{rate:.1%}" if rate is not None else "—"
        lines.append(
            f"| {name} | {group['answered']} | {group['judged']} | {group['invalid_verdicts']} | "
            f"{group['total_claims']} | {support} | {group['answers_all_supported']} | "
            f"{group['answers_with_unsupported']} |"
        )
    usage = summary["judge_usage"]
    cost = usage["cost_usd"]
    estimate = f"${cost:.6f}" if cost is not None else "unknown"
    lines.extend(
        [
            "",
            (
                f"Judge usage was {usage['prompt_tokens']} input tokens "
                f"({usage['cached_prompt_tokens']} cached) and {usage['completion_tokens']} output tokens. "
                f"Estimated cost was {estimate}."
            ),
        ]
    )
    if "agreement" in summary:
        a = summary["agreement"]
        rate = f"{a['rate']:.1%}" if a["rate"] is not None else "—"
        lines.extend(
            [
                "",
                "## Owner agreement",
                "",
                f"Matched {a['matches']} of {a['compared']} labeled answers with valid verdicts ({rate}).",
            ]
        )
        lines.extend(
            f"- {r['id']} · Owner {r['owner']}, judge {r['judge']}" for r in a["disagreements"]
        )
        if a["missing_labels"]:
            lines.append("Missing owner labels for " + ", ".join(a["missing_labels"]))
    for title, key, field in [
        ("Unsupported claims", "unsupported", "claim"),
        ("Invalid verdicts", "invalid_cases", "error"),
    ]:
        lines.extend(["", f"## {title}", ""])
        lines.extend(f"- {r['id']} · {r[field]}" for r in summary[key])
        if not summary[key]:
            lines.append("None.")
    return "\n".join(lines) + "\n"


def load_labels(path):
    labels = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            label = row["owner_label"].strip().upper()
            if label not in ("PASS", "FAIL") or row["case"] in labels:
                raise ValueError("Expected one PASS or FAIL label per case")
            labels[row["case"]] = label
    return labels


def run(
    passages,
    out,
    judge_factory,
    *,
    model=DEFAULT_MODEL,
    workers=4,
    resume=False,
    owner_labels=None,
    rates=None,
    prior_results=None,
    flagged_only=False,
):
    if model not in RATES:
        raise ValueError("Unsupported judge model")
    if flagged_only and not prior_results:
        raise ValueError("Flagged cases require prior results")
    effort = os.getenv("LLM_REASONING_EFFORT", "none") if model.startswith("gpt-5") else None
    for name in ("results.jsonl", "summary.json", "README.md"):
        target = out / name
        if target.is_symlink() or (target.exists() and target.samefile(passages)):
            raise ValueError("Report output overlaps a private file or symbolic link")
    cases = load_cases(passages)
    if prior_results:
        ids = [
            row["id"]
            for row in read_jsonl(prior_results)
            if row["status"] == "judged" and (not flagged_only or row["n_unsupported"])
        ]
        if (
            not ids
            or len(ids) != len(set(ids))
            or any(key not in cases or cases[key]["status"] != "answered" for key in ids)
        ):
            raise ValueError("Prior verdicts must match unique saved answers")
        cases = {key: cases[key] for key in ids}
    labels = load_labels(owner_labels) if owner_labels else None
    out.mkdir(parents=True, exist_ok=True)
    path = out / "results.jsonl"
    rows = read_jsonl(path) if resume and path.exists() else []
    finished = {r["id"] for r in rows}
    if len(finished) != len(rows) or not finished <= cases.keys():
        raise ValueError("Resume results do not match the input cases")
    if resume and (out / "summary.json").exists():
        previous = json.loads((out / "summary.json").read_text())
        if previous["model"] != model or previous.get("reasoning_effort") != effort:
            raise ValueError("Resume requires the same judge model and effort")
    with (
        path.open("a" if resume else "w", encoding="utf-8") as stream,
        ThreadPoolExecutor(workers) as pool,
    ):
        futures = [
            pool.submit(audit_case, case, judge_factory)
            for key, case in cases.items()
            if key not in finished
        ]
        for future in as_completed(futures):
            row = future.result()
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            rows.append(row)
    summary = summarize(sorted(rows, key=lambda r: r["id"]), model, labels, rates)
    if effort:
        summary["reasoning_effort"] = effort
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    (out / "README.md").write_text(render(summary))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--passages", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--judge", "--model", choices=RATES, default=DEFAULT_MODEL)
    parser.add_argument("--prior-results", type=Path, help="Only rejudge previously judged answers")
    parser.add_argument(
        "--flagged-only", action="store_true", help="Only rejudge previously flagged answers"
    )
    parser.add_argument("--allow-hosted", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--owner-labels", type=Path)
    parser.add_argument(
        "--usd-per-million",
        type=float,
        nargs=3,
        metavar=("INPUT", "CACHED", "OUTPUT"),
        help="Override the judge token prices for cost estimates",
    )
    args = parser.parse_args(argv)
    if args.flagged_only and not args.prior_results:
        parser.error("--flagged-only requires --prior-results")
    if not args.allow_hosted:
        parser.error("Hosted judging requires --allow-hosted")
    if args.workers < 1:
        parser.error("--workers must be positive")
    if args.usd_per_million and not all(0 <= rate < float("inf") for rate in args.usd_per_million):
        parser.error("Token prices must be finite and nonnegative")
    key = os.getenv("JUDGE_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not key:
        parser.error("Set JUDGE_API_KEY or OPENAI_API_KEY")

    def judge_factory():
        return ChatLLM(
            args.judge,
            "https://api.openai.com/v1",
            key,
            max_tokens=1000,
            response_format=CLAIM_FORMAT,
        )

    run(
        args.passages,
        args.out,
        judge_factory,
        model=args.judge,
        workers=args.workers,
        resume=args.resume,
        owner_labels=args.owner_labels,
        rates=args.usd_per_million,
        prior_results=args.prior_results,
        flagged_only=args.flagged_only,
    )


if __name__ == "__main__":
    main()
