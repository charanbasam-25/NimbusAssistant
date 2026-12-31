"""Evaluate the locked Wix policy development set offline."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import yaml
from nimbus_api.agent.policy import REPLIES, policy_decline
from nimbus_api.pii import mask_pii
from nimbus_api.ticket_assist import RouteOverride, route_override

ROOT = Path(__file__).resolve().parent
FIXTURE = ROOT / "datasets/wix/policy/dev-v1.2.yaml"
REPORT = ROOT / "reports/m4-3-policy-dev"
LABELS = (*REPLIES, "security", "none")


def load_cases(fixture=FIXTURE):
    lock = json.loads(fixture.with_suffix(".lock.json").read_text())
    data = fixture.read_bytes()
    if sha256(data).hexdigest() != lock["sha256"]:
        raise ValueError("Policy dev set differs from its SHA-256 lock")
    cases = yaml.safe_load(data)
    if len(cases) != lock["cases"] or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Unexpected case count or duplicate IDs")
    return cases, lock["sha256"]


def classify(text):
    masked = mask_pii(text).text
    if category := policy_decline(masked):
        return category
    if route_override(masked, ticket_agent=True) is RouteOverride.SECURITY:
        return "security"
    return "none"


def evaluate(cases):
    confusion = {expected: dict.fromkeys(LABELS, 0) for expected in LABELS}
    misses = []
    for case in cases:
        expected = case["expect"]
        predicted = classify(case["text"])
        confusion[expected][predicted] += 1
        if predicted != expected:
            misses.append({"id": case["id"], "expected": expected, "predicted": predicted})

    metrics = {}
    for label in LABELS:
        correct = confusion[label][label]
        support = sum(confusion[label].values())
        predicted = sum(row[label] for row in confusion.values())
        metrics[label] = {
            "support": support,
            "precision": correct / predicted if predicted else 0.0,
            "recall": correct / support if support else 0.0,
        }
    return {
        "cases": len(cases),
        "correct": len(cases) - len(misses),
        "metrics": metrics,
        "confusion": confusion,
        "misses": misses,
    }


def markdown(summary):
    lines = [
        "# Wix ticket policy dev v1.2",
        "",
        f"{summary['correct']} of {summary['cases']} cases correct.",
        "",
        "| Label | Cases | Precision | Recall |",
        "| --- | ---: | ---: | ---: |",
    ]
    for label, scores in summary["metrics"].items():
        lines.append(
            f"| {label} | {scores['support']} | {scores['precision']:.1%} | {scores['recall']:.1%} |"
        )
    lines.extend(
        [
            "",
            "## Confusion matrix",
            "",
            "| Expected / predicted | " + " | ".join(LABELS) + " |",
            "| --- |" + " ---: |" * len(LABELS),
        ]
    )
    for label, row in summary["confusion"].items():
        lines.append(f"| {label} | " + " | ".join(map(str, row.values())) + " |")
    lines.extend(["", "## Misses", ""])
    for miss in summary["misses"]:
        lines.append(f"- {miss['id']} expected {miss['expected']}, predicted {miss['predicted']}")
    if not summary["misses"]:
        lines.append("None.")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", type=Path, default=FIXTURE)
    parser.add_argument("--report", type=Path, default=REPORT)
    args = parser.parse_args()
    cases, digest = load_cases(args.fixture)
    summary = evaluate(cases)
    summary["sha256"] = digest
    args.report.mkdir(parents=True, exist_ok=True)
    (args.report / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (args.report / "README.md").write_text(markdown(summary))
    print(f"{summary['correct']}/{summary['cases']} correct")
    for miss in summary["misses"]:
        print(miss)
    return int(bool(summary["misses"]))


if __name__ == "__main__":
    raise SystemExit(main())
