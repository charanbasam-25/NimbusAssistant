import stat

import pytest
from run_wix_answers_v2 import collect, public_case, summarize


def row(**updates):
    return {
        "question_id": "expert:1",
        "gold_ids": ["gold"],
        "candidate_ids": ["gold"],
        "selected_ids": ["gold"],
        "cited_ids": ["gold"],
        "status": "answered",
        "detail": "valid_numbers",
        "answer": "private",
        "query": "private",
        "passages": [{"text": "private"}],
        "usage": {"completion_tokens": 4},
        **updates,
    }


@pytest.mark.parametrize(
    ("updates", "verdict", "expected"),
    [
        ({}, "pass", "gold_cited_and_judge_pass"),
        (
            {"candidate_ids": [], "selected_ids": [], "cited_ids": []},
            "pass",
            "no_gold_in_candidates",
        ),
        ({"selected_ids": [], "cited_ids": []}, "pass", "no_gold_in_selected"),
        ({"status": "abstained", "cited_ids": []}, "not_applicable", "abstained"),
        ({"cited_ids": ["alternative"]}, "pass", "no_gold_citation"),
        ({}, "fail", "judge_fail"),
        ({}, "invalid", "judge_invalid"),
        ({"status": "blocked"}, "not_applicable", "blocked"),
    ],
)
def test_failure_triage_keeps_only_masked_public_evidence(updates, verdict, expected):
    result = public_case(row(**updates), {"judge_label": verdict, "judge_usage": {}})
    assert result["triage"] == expected
    assert {"query", "answer", "passages", "judge_reason"}.isdisjoint(result)


def test_summary_counts_ungraded_cases_separately():
    labels = ["pass", "fail", "invalid", "not_applicable"]
    rows = [
        public_case(row(), {"judge_label": label, "judge_usage": {}})
        for label in labels
    ]
    report = summarize(rows)
    assert report["questions"] == 4
    assert report["judge_scored"] == 2
    assert report["faithfulness_among_graded"] == 0.5
    assert report["answer_usage"] == {"completion_tokens": 16}


def test_checkpoint_is_private_and_reuses_existing_rows(tmp_path):
    target = tmp_path / "answers.jsonl"
    assert collect(
        target, [("case", "case")], lambda value: {"question_id": value}
    ) == [{"question_id": "case"}]
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert collect(
        target,
        [("case", "case")],
        lambda _: pytest.fail("Already saved"),
    ) == [{"question_id": "case"}]
