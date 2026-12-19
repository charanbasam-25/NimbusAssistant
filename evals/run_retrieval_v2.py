"""Score retrieval on pinned WixQA and isolated, held-out TechQA."""

import argparse
import hashlib
import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from statistics import fmean
from zipfile import ZipFile

import psycopg
from ingest_corpus import TOKEN_PATTERN
from nimbus_api.config import REPOSITORY_ROOT, database_url, load_tenant_config
from nimbus_api.dense import CANDIDATE_LIMIT, model_spec, search_dense_pages
from nimbus_api.hybrid import hybrid_candidates
from nimbus_api.pii import mask_pii
from nimbus_api.retrieval import search_bm25, search_chunks, top_k_documents
from psycopg.conninfo import make_conninfo

ROOT = REPOSITORY_ROOT
WIX = "Wix/WixQA"
TECHQA = "nvidia/TechQA-RAG-Eval"
COHORTS = {
    "expert": (WIX, "wixqa_expertwritten/test.jsonl", "expert"),
    "synthetic": (WIX, "wixqa_synthetic/test.jsonl", "LLM-labelled"),
    "simulated": (WIX, "wixqa_simulated/test.jsonl", "upstream-unreviewed"),
    "techqa": (TECHQA, "train.json", "upstream-unreviewed"),
}
DEPTH = CANDIDATE_LIMIT
METRICS = ("recall_at_5", "mrr", "ndcg_at_10")


@dataclass(frozen=True)
class Case:
    row_id: str
    question: str
    gold_ids: tuple[str, ...]
    answerable: bool


def checked_file(root, dataset, entry, filename):
    path = root / "data/hf" / dataset / entry["revision"] / filename
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != entry["files"][filename]["sha256"]:
        raise ValueError(f"Pinned checksum mismatch for {dataset}/{filename}")
    return path


def load_cases(root, cohort):
    dataset, filename, tier = COHORTS[cohort]
    manifest = json.loads(
        (root / "docs/corpus-manifest-v2.json").read_text(encoding="utf-8")
    )
    entry = manifest["datasets"][dataset]
    content = checked_file(root, dataset, entry, filename).read_text(encoding="utf-8")
    if cohort == "techqa":
        raw = json.loads(content)
        cases = [
            Case(
                row["id"],
                row["question"],
                tuple(
                    dict.fromkeys(context["filename"] for context in row["contexts"])
                ),
                not row["is_impossible"],
            )
            for row in raw
        ]
    else:
        raw = [json.loads(line) for line in content.splitlines()]
        # WixQA distributes these rows without question IDs. Preserve the pinned row number.
        cases = [
            Case(
                f"{cohort}:{number}",
                row["question"],
                tuple(dict.fromkeys(row["article_ids"])),
                True,
            )
            for number, row in enumerate(raw, start=1)
        ]
    if (
        len(cases) != entry["files"][filename]["rows"]
        or len({case.row_id for case in cases}) != len(cases)
        or any(
            not case.question.strip() or case.answerable != bool(case.gold_ids)
            for case in cases
        )
    ):
        raise ValueError(f"Invalid pinned rows in {dataset}/{filename}")
    return dataset, filename, tier, entry, cases


def score(ranked_ids, gold_ids):
    """Score binary document relevance once per distinct ID."""
    ranked = list(dict.fromkeys(ranked_ids))[:DEPTH]
    gold = set(gold_ids)
    if not gold:
        return dict.fromkeys(METRICS)
    relevant_ranks = [rank for rank, item in enumerate(ranked, 1) if item in gold]
    ideal_dcg = sum(
        1 / math.log2(rank + 1) for rank in range(1, min(10, len(gold)) + 1)
    )
    return {
        "recall_at_5": sum(rank <= 5 for rank in relevant_ranks) / len(gold),
        "mrr": 1 / relevant_ranks[0] if relevant_ranks else 0.0,
        "ndcg_at_10": sum(
            1 / math.log2(rank + 1) for rank in relevant_ranks if rank <= 10
        )
        / ideal_dcg,
    }


def evaluate(cases, search: Callable, available_ids):
    rows = []
    for number, case in enumerate(cases, start=1):
        hits = top_k_documents(search(mask_pii(case.question).text), DEPTH)
        retrieved = [hit["source_path"] for hit in hits]
        unknown = set(retrieved) - available_ids
        if unknown:
            raise ValueError("Retriever returned results outside the evaluation corpus")
        missing_gold = sorted(set(case.gold_ids) - available_ids)
        rows.append(
            {
                "question_id": case.row_id,
                "answerable": case.answerable,
                "gold_ids": case.gold_ids,
                "retrieved_ids": retrieved,
                "missing_gold_ids": missing_gold,
                **score(retrieved, case.gold_ids),
            }
        )
        if number % 50 == 0:
            print(f"Scored {number}/{len(cases)} questions", flush=True)
    return rows


def summarize(rows):
    scored = [row for row in rows if row["answerable"]]
    return {
        "questions": len(rows),
        "scored_questions": len(scored),
        "unanswerable_questions": len(rows) - len(scored),
        "questions_with_missing_gold": sum(
            bool(row["missing_gold_ids"]) for row in scored
        ),
        **{
            metric: fmean(row[metric] for row in scored) if scored else None
            for metric in METRICS
        },
    }


def wix_coverage(connection, revision, expected_articles):
    """Reject mixed or incomplete snapshots and report searchable article coverage."""
    rows = connection.execute(
        """
        SELECT d.source_path, d.source_commit, d.metadata->>'dataset', bool_or(NOT c.flagged)
        FROM documents d LEFT JOIN chunks c ON c.document_id = d.id AND c.tenant_id = d.tenant_id
        WHERE d.tenant_id = 'wix' AND d.audience = 'public' AND d.region = 'global'
        GROUP BY d.id
        """
    ).fetchall()
    ids = {row[0] for row in rows}
    if (
        len(rows) != expected_articles
        or len(ids) != expected_articles
        or any(row[1] != revision or row[2] != WIX for row in rows)
    ):
        raise ValueError("Import exactly the pinned WixQA corpus before evaluation")
    return ids, {row[0] for row in rows if row[3]}


def stage_techqa(connection, archive_path, revision, expected_documents):
    """Shadow serving tables for this connection with the full archive only."""
    connection.execute("""
        CREATE TEMP TABLE documents (
            id integer PRIMARY KEY, tenant_id text NOT NULL, source_path text NOT NULL,
            source_url text, title text, source_commit text NOT NULL,
            audience text NOT NULL, region text NOT NULL
        );
        CREATE TEMP TABLE chunks (
            id integer PRIMARY KEY, document_id integer NOT NULL REFERENCES documents(id),
            tenant_id text NOT NULL, ordinal integer NOT NULL DEFAULT 0, heading text,
            content text NOT NULL, token_count integer NOT NULL, flagged boolean NOT NULL DEFAULT false,
            embedding_input text, content_hash text, embedding_spec jsonb, processing jsonb,
            bm25_text tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
        )
    """)
    ids = set()
    replaced = 0
    with ZipFile(archive_path) as archive:
        names = [entry for entry in archive.infolist() if not entry.is_dir()]
        with connection.cursor().copy(
            "COPY pg_temp.documents (id, tenant_id, source_path, source_commit, audience, region) FROM STDIN"
        ) as copy:
            for number, entry in enumerate(names, start=1):
                filename = PurePosixPath(entry.filename).name
                if filename in ids or not filename.endswith(".txt"):
                    raise ValueError("Unexpected or repeated TechQA archive filename")
                ids.add(filename)
                copy.write_row(
                    (number, "techqa", filename, revision, "public", "global")
                )
        with connection.cursor().copy(
            "COPY pg_temp.chunks (id, document_id, tenant_id, content, token_count) FROM STDIN"
        ) as copy:
            for number, entry in enumerate(names, start=1):
                raw = archive.read(entry)
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    text = raw.decode("utf-8", errors="replace")
                    replaced += 1
                copy.write_row(
                    (
                        number,
                        number,
                        "techqa",
                        text.replace("\x00", ""),
                        max(1, sum(1 for _ in TOKEN_PATTERN.finditer(text))),
                    )
                )
    if len(ids) != expected_documents:
        raise ValueError("TechQA archive count differs from the pinned manifest")
    connection.execute("""
        CREATE INDEX ON pg_temp.chunks USING gin (bm25_text) WHERE NOT flagged;
        ANALYZE pg_temp.documents;
        ANALYZE pg_temp.chunks
    """)
    return ids, replaced


def wix_search(connection, mode):
    # This is a benchmark of Wix public evidence, independent of a live user's account.
    if mode == "dense":
        return lambda query: search_dense_pages(
            connection, query, "guest", DEPTH, tenant_id="wix"
        )
    if mode == "hybrid":
        weights = load_tenant_config("wix").retrieval.weights
        return lambda query: hybrid_candidates(
            connection, query, "guest", "wix", weights
        )
    ranker = search_bm25 if mode == "bm25" else search_chunks
    return lambda query: ranker(connection, query, "guest", DEPTH, tenant_id="wix")


def save_results(output, prefix, report, rows):
    output.mkdir(parents=True, exist_ok=True)
    filename = f"{prefix}.jsonl"
    (output / filename).write_text(
        "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )
    report["per_question"] = filename
    (output / f"{prefix}.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", choices=["wix", "techqa"], required=True)
    parser.add_argument("--set", dest="cohort", choices=COHORTS, required=True)
    parser.add_argument(
        "--mode", choices=["keyword", "dense", "bm25", "hybrid"], required=True
    )
    parser.add_argument(
        "--limit", type=int, help="Score only the first N questions for smoke testing"
    )
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "data/processed/retrieval-v2"
    )
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    techqa = args.cohort == "techqa"
    if (args.tenant == "techqa") != techqa or (techqa and args.mode != "bm25"):
        parser.error(
            "Use --tenant wix with Wix sets, or --tenant techqa --set techqa --mode bm25"
        )

    dataset, filename, tier, entry, cases = load_cases(ROOT, args.cohort)
    picked = cases[: args.limit]
    with psycopg.connect(
        make_conninfo(database_url(), options="-c search_path=pg_temp,public")
    ) as db:
        report = {
            "dataset": dataset,
            "dataset_revision": entry["revision"],
            "source_file": filename,
            "tenant": args.tenant,
            "set": args.cohort,
            "label_tier": tier,
            "mode": args.mode,
            "candidate_depth": DEPTH,
            "mrr_depth": DEPTH,
            "available_questions": len(cases),
        }
        if techqa:
            archive = checked_file(ROOT, dataset, entry, "corpus.zip")
            corpus_ids, replaced = stage_techqa(
                db,
                archive,
                entry["revision"],
                entry["files"]["corpus.zip"]["archive_files"],
            )
            available = corpus_ids
            search = lambda query: search_bm25(
                db, query, "guest", DEPTH, tenant_id="techqa"
            )
            report["docs_with_decode_replacement"] = replaced
        else:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            corpus_ids, available = wix_coverage(
                db,
                entry["revision"],
                entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
            )
            search = wix_search(db, args.mode)
            if args.mode in {"dense", "hybrid"}:
                report["embedding_model"] = model_spec()
            if args.mode == "hybrid":
                report["hybrid_weights"] = load_tenant_config(
                    "wix"
                ).retrieval.weights.model_dump()

        unknown_gold = {gold for case in cases for gold in case.gold_ids} - corpus_ids
        if unknown_gold:
            raise ValueError(
                f"{len(unknown_gold)} gold IDs are absent from the pinned corpus"
            )
        print(
            f"Evaluating {len(picked)} {args.cohort} questions with {args.mode}",
            flush=True,
        )
        rows = evaluate(picked, search, available)
        if "embedding_model" in report and model_spec() != report["embedding_model"]:
            raise ValueError("The embedding model changed during evaluation")
        report.update(
            {
                "corpus_documents": len(corpus_ids),
                "searchable_documents": len(available),
            }
        )
        report.update(summarize(rows))

    prefix = f"{args.cohort}-{args.mode}"
    if len(picked) < len(cases):
        prefix += f"-limit{len(picked)}"
    save_results(args.output_dir, prefix, report, rows)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
