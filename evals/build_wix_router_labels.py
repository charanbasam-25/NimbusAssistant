"""Freeze weak router labels from pinned Wix gold article types."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from run_retrieval_v2 import ROOT, WIX, checked_file, load_cases

DIRECTORY = ROOT / "evals/datasets/wix/router"
EXPERT = DIRECTORY / "expert-article-type.jsonl"
MANUAL = DIRECTORY / "manual-30.jsonl"
LOCK = DIRECTORY / "manifest.json"
COMPATIBLE = {
    "article": ("how_to", "troubleshoot"),
    "feature_request": ("feature_request",),
    "known_issue": ("troubleshoot",),
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def derived_rows(cases, article_types):
    rows = []
    for case in cases:
        try:
            types = sorted({article_types[article_id] for article_id in case.gold_ids})
        except KeyError as error:
            raise ValueError(f"Gold article is missing: {case.row_id}") from error
        compatible = sorted({intent for kind in types for intent in COMPATIBLE[kind]})
        rows.append(
            {
                "id": case.row_id,
                "query": case.question,
                "gold_article_ids": list(case.gold_ids),
                "source_article_types": types,
                "compatible_intents": compatible,
                "provenance": "upstream-gold-article-type/weak-intent-proxy",
            }
        )
    if len(rows) != 200 or len({row["id"] for row in rows}) != 200:
        raise ValueError("Expected 200 distinct Wix expert questions")
    return rows


def main():
    if EXPERT.exists() or LOCK.exists():
        raise SystemExit("Router labels are already frozen")
    _, _, _, entry, cases = load_cases(ROOT, "expert")
    kb = checked_file(ROOT, WIX, entry, "wix_kb_corpus/wix_kb_corpus.jsonl")
    article_types = {
        row["id"]: row["article_type"]
        for row in (
            json.loads(line) for line in kb.read_text(encoding="utf-8").splitlines()
        )
    }
    manual = [
        json.loads(line) for line in MANUAL.read_text(encoding="utf-8").splitlines()
    ]
    if (
        len(manual) != 30
        or len({row["id"] for row in manual}) != 30
        or Counter(row["intent"] for row in manual)
        != {"ticket_status": 10, "create_ticket": 10, "out_of_scope": 10}
        or any(row.get("provenance") != "assistant-manual" for row in manual)
    ):
        raise ValueError(
            "Manual router labels must be 30 distinct assistant-authored cases"
        )
    rows = derived_rows(cases, article_types)
    EXPERT.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    LOCK.write_text(
        json.dumps(
            {
                "dataset": WIX,
                "revision": entry["revision"],
                "expert_rows": len(rows),
                "manual_rows": len(manual),
                "expert_sha256": sha256(EXPERT),
                "manual_sha256": sha256(MANUAL),
                "provenance": {
                    "expert": "upstream-gold-article-type/weak-intent-proxy",
                    "manual": "assistant-manual/not-owner-reviewed",
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print("Locked 200 expert source-type proxies and 30 assistant-manual labels")


if __name__ == "__main__":
    main()
