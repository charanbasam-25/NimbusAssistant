"""Calibrate the two-article known-issue gate against pinned WixQA with local BGE-M3."""

import json
from dataclasses import dataclass

import psycopg
from ingest_wixqa import TENANT, digest, pinned_articles
from nimbus_api.config import REPOSITORY_ROOT, database_url
from nimbus_api.dense import embed, model_spec, search_known_issues
from nimbus_api.pii import mask_pii
from run_retrieval_v2 import load_cases

OUTPUT = REPOSITORY_ROOT / "evals/reports/known-issue-calibration"


@dataclass(frozen=True)
class ScoredQuestion:
    question: str
    gold_ids: tuple[str, ...]
    hits: list[dict]


def split_cases(issue_ids):
    dev, test = [], []
    for cohorts, positive in [(("synthetic",), True), (("expert", "simulated"), False)]:
        cases = [
            case
            for cohort in cohorts
            for case in load_cases(REPOSITORY_ROOT, cohort)[-1]
            if bool(issue_ids.intersection(case.gold_ids)) == positive
        ]
        cases.sort(key=lambda case: digest(case.question))
        midpoint = len(cases) // 2
        dev.extend(cases[:midpoint])
        test.extend(cases[midpoint:])
    return dev, test


def score_cases(db, spec, cases, issue_ids):
    scored = []
    for start in range(0, len(cases), 16):
        batch = cases[start : start + 16]
        queries = [mask_pii(case.question).text for case in batch]
        for case, query, vector in zip(batch, queries, embed(queries), strict=True):
            hits = search_known_issues(db, query, "guest", TENANT, spec=spec, query_vector=vector)
            gold = tuple(id_ for id_ in case.gold_ids if id_ in issue_ids)
            scored.append(ScoredQuestion(case.question, gold, hits))
    return scored


def metrics(rows, threshold):
    positives = negatives = shown = correct = recalled = false_positives = 0
    for row in rows:
        visible = [hit for hit in row.hits[:2] if hit["score"] >= threshold]
        matches = sum(hit["source_path"] in row.gold_ids for hit in visible)
        shown += len(visible)
        correct += matches
        if row.gold_ids:
            positives += 1
            recalled += bool(matches)
        else:
            negatives += 1
            false_positives += bool(visible)
    return {
        "threshold": threshold,
        "positives": positives,
        "negatives": negatives,
        "shown": shown,
        "correct": correct,
        "recalled": recalled,
        "false_positives": false_positives,
        "precision": correct / shown if shown else 0.0,
        "recall": recalled / positives if positives else 0.0,
        "false_positive_rate": false_positives / negatives if negatives else 0.0,
    }


def calibrate(dev, test):
    sweep = [metrics(dev, step / 100) for step in range(30, 91)]
    threshold = next((row["threshold"] for row in sweep if row["precision"] >= 0.90), None)
    negatives = sorted(
        (row for row in dev + test if not row.gold_ids and row.hits),
        key=lambda row: row.hits[0]["score"],
        reverse=True,
    )
    return {
        "dev": sweep,
        "selected_threshold": threshold,
        "test": metrics(test, threshold) if threshold is not None else None,
        "highest_scoring_negatives": [
            {
                "question": row.question,
                "title": row.hits[0]["title"],
                "similarity": row.hits[0]["score"],
            }
            for row in negatives[:10]
        ],
    }


def markdown(summary):
    test = summary["test"]
    lines = [
        "# WixQA known-issue calibration",
        "",
        "Local BGE-M3 cosine search ranked guest-visible Wix issues by their best chunk.",
        "The gate shows up to two articles at or above the threshold.",
        "Synthetic positives and pooled expert and simulated negatives were each sorted by",
        "SHA-256 of the question. The first half went to dev and the rest to test.",
        "",
        "Precision counts correct articles among all shown. Recall counts positives with",
        "a gold article shown. The false-positive rate counts negatives with any article shown.",
        "A threshold showing zero articles scores zero precision.",
        "",
    ]
    if test:
        lines.append(
            f"At **{test['threshold']:.2f}**, the lowest threshold reaching 90% dev precision, "
            f"test precision was **{test['precision']:.1%}** ({test['correct']}/{test['shown']}) "
            f"and recall was **{test['recall']:.1%}** ({test['recalled']}/{test['positives']}). "
            f"False positives occurred on {test['false_positives']} of {test['negatives']} negatives."
        )
    else:
        lines.append("No threshold reached 90% dev precision.")
    lines.extend(
        [
            "",
            "## Development sweep",
            "",
            "| Threshold | Precision | Recall | False-positive rate |",
            "| ---: | ---: | ---: | ---: |",
        ]
    )
    for row in summary["dev"]:
        lines.append(
            f"| {row['threshold']:.2f} | {row['precision']:.2%} | "
            f"{row['recall']:.2%} | {row['false_positive_rate']:.2%} |"
        )
    lines.extend(["", "## Highest-scoring negatives across both splits", ""])
    for row in summary["highest_scoring_negatives"]:
        lines.append(f"- {row['similarity']:.4f} · {row['question']} — {row['title']}")
    return "\n".join(lines) + "\n"


def main():
    revision, articles = pinned_articles()
    issue_ids = {article.id for article in articles if article.article_type == "known_issue"}
    dev, test = split_cases(issue_ids)
    spec = model_spec()
    with psycopg.connect(database_url()) as db:
        indexed = db.execute(
            """SELECT source_path, source_commit FROM documents
               WHERE tenant_id = %s AND metadata->>'article_type' = 'known_issue'""",
            (TENANT,),
        ).fetchall()
        if set(indexed) != {(id_, revision) for id_ in issue_ids} or len(indexed) != len(issue_ids):
            raise ValueError("Wix known issues must match the pinned corpus")
        dev_scores = score_cases(db, spec, dev, issue_ids)
        test_scores = score_cases(db, spec, test, issue_ids)
    summary = {"revision": revision, "embedding": spec, **calibrate(dev_scores, test_scores)}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (OUTPUT / "README.md").write_text(markdown(summary), encoding="utf-8")
    print(summary["test"] or "No threshold reached 90% dev precision")


if __name__ == "__main__":
    main()
