import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile

import psycopg
import pytest
from nimbus_api.config import database_url
from nimbus_api.retrieval import search_bm25
from run_retrieval_v2 import (
    Case,
    checked_file,
    evaluate,
    load_cases,
    score,
    stage_techqa,
    summarize,
)


def test_metrics_score_multiple_gold_ids_once_and_use_separate_cutoffs():
    ranked = ["noise", "a", "a", "noise2", "noise3", "noise4", "b"]
    result = score(ranked, ("a", "b"))
    assert result["recall_at_5"] == 0.5
    assert result["mrr"] == 0.5
    assert result["ndcg_at_10"] == pytest.approx(
        (1 / math.log2(3) + 1 / math.log2(7)) / (1 + 1 / math.log2(3))
    )


def test_evaluator_keeps_unanswerable_rows_and_uses_full_gold_denominator():
    cases = [
        Case(
            "1", "Find a setting for person@example.test", ("one", "not-indexed"), True
        ),
        Case("2", "No matching evidence", (), False),
    ]

    def search(query):
        assert "person@example.test" not in query
        return [{"source_path": "one"}, {"source_path": "one"}]

    rows = evaluate(cases, search, {"one"})
    assert rows[0]["missing_gold_ids"] == ["not-indexed"]
    assert rows[0]["retrieved_ids"] == ["one"]
    assert rows[1]["mrr"] is None
    assert summarize(rows) == {
        "questions": 2,
        "scored_questions": 1,
        "unanswerable_questions": 1,
        "questions_with_missing_gold": 1,
        "recall_at_5": 0.5,
        "mrr": 1.0,
        "ndcg_at_10": pytest.approx(1 / (1 + 1 / math.log2(3))),
    }


def test_evaluator_rejects_cross_corpus_hits():
    with pytest.raises(ValueError, match="outside"):
        evaluate(
            [Case("1", "find my page", ("one",), True)],
            lambda query: [{"source_path": "another-tenant"}],
            {"one"},
        )


def test_checksum_verification_rejects_modified_download(tmp_path):
    dataset = "test/fixture"
    name = "train.json"
    path = tmp_path / "data/hf" / dataset / "fixed" / name
    path.parent.mkdir(parents=True)
    path.write_bytes(b"modified")
    with pytest.raises(ValueError, match="checksum mismatch"):
        checked_file(
            tmp_path,
            dataset,
            {"revision": "fixed", "files": {name: {"sha256": "bad"}}},
            name,
        )


@pytest.mark.integration
def test_techqa_bm25_uses_only_session_local_archive(tmp_path: Path):
    path = tmp_path / "corpus.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("corpus/solution.txt", "widget cooldown cooldown steps")
        archive.writestr("corpus/other.txt", "paper weights")
    with psycopg.connect(database_url()) as db:
        before = db.execute("SELECT count(*) FROM public.documents").fetchone()
        ids, replacements = stage_techqa(db, path, "test-rev", 2)
        assert ids == {"solution.txt", "other.txt"}
        assert replacements == 0
        hits = search_bm25(db, "cooldown", "guest", tenant_id="techqa")
        assert [hit["source_path"] for hit in hits] == ["solution.txt"]
        assert search_bm25(db, "cooldown", "guest", tenant_id="wix") == []
        assert before == db.execute("SELECT count(*) FROM public.documents").fetchone()


@pytest.mark.parametrize("cohort", ["expert", "simulated", "techqa"])
def test_load_cases_preserves_pinned_question_and_gold_ids(tmp_path, cohort):
    from run_retrieval_v2 import COHORTS

    dataset, filename, expected_tier = COHORTS[cohort]
    if cohort == "techqa":
        payload = json.dumps(
            [
                {
                    "id": "original",
                    "question": "where is it?",
                    "is_impossible": False,
                    "answer": "reference-only",
                    "contexts": [{"filename": "file.txt", "text": "ignored"}],
                },
                {
                    "id": "decline",
                    "question": "what about this?",
                    "is_impossible": True,
                    "answer": "-",
                    "contexts": [],
                },
            ]
        )
        expected = [
            Case("original", "where is it?", ("file.txt",), True),
            Case("decline", "what about this?", (), False),
        ]
    else:
        payload = json.dumps(
            {
                "question": "where is it?",
                "answer": "reference-only",
                "article_ids": ["source-id"],
            }
        )
        expected = [Case(f"{cohort}:1", "where is it?", ("source-id",), True)]
    path = tmp_path / "data/hf" / dataset / "fixed" / filename
    path.parent.mkdir(parents=True)
    path.write_text(payload, encoding="utf-8")
    manifest = tmp_path / "docs/corpus-manifest-v2.json"
    manifest.parent.mkdir()
    manifest.write_text(
        json.dumps(
            {
                "datasets": {
                    dataset: {
                        "revision": "fixed",
                        "files": {
                            filename: {
                                "rows": len(expected),
                                "sha256": hashlib.sha256(payload.encode()).hexdigest(),
                            }
                        },
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    name, source, tier, _, cases = load_cases(tmp_path, cohort)
    assert (name, source, tier, cases) == (dataset, filename, expected_tier, expected)
