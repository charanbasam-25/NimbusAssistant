import stat

import pytest
from run_wix_answers_v2 import collect, public_case, summarize


@pytest.mark.parametrize(
    "model", ["gpt-4.1-mini-2025-04-14", "gpt-5.4-mini-2026-03-17", "gpt-5.4-2026-03-05"]
)
def test_pinned_answer_models_are_accepted(monkeypatch, capsys, model):
    import sys

    import run_wix_answers_v2 as replay

    monkeypatch.setattr(
        sys,
        "argv",
        ["runner", "--answer-model", model, "--profile", "direct-tuned", "--limit", "1"],
    )
    with pytest.raises(SystemExit):
        replay.main()
    assert "requires the full frozen expert set" in capsys.readouterr().err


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
    rows = [public_case(row(), {"judge_label": label, "judge_usage": {}}) for label in labels]
    report = summarize(rows)
    assert report["questions"] == 4
    assert report["judge_scored"] == 2
    assert report["faithfulness_among_graded"] == 0.5
    assert report["answer_usage"] == {"completion_tokens": 16}


def test_checkpoint_is_private_and_reuses_existing_rows(tmp_path):
    target = tmp_path / "answers.jsonl"
    assert collect(target, [("case", "case")], lambda value: {"question_id": value}) == [
        {"question_id": "case"}
    ]
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert collect(
        target,
        [("case", "case")],
        lambda _: pytest.fail("Already saved"),
    ) == [{"question_id": "case"}]


@pytest.mark.parametrize(
    ("profile", "expected_cap", "expected_depth"),
    [("v1-direct-frozen", None, 20), ("direct-tuned", 768, 40)],
)
def test_replay_profiles_use_distinct_retrieval_and_budget(
    monkeypatch, profile, expected_cap, expected_depth
):
    from contextlib import nullcontext
    from types import SimpleNamespace

    import run_wix_answers_v2 as replay
    from run_retrieval_v2 import Case

    passage = {
        "chunk_id": "chunk",
        "source_path": "gold",
        "source_url": "synthetic://fixture",
        "heading": None,
        "content": "Fixture source.",
        "score": 0.8,
    }
    calls = []

    def dense(db, query, persona, tenant):
        assert tenant == "wix"
        calls.append(20)
        return [passage]

    def hybrid(db, query, persona, tenant, weights, *, depth):
        assert tenant == "wix" and weights.dense == weights.bm25 == 0.5
        calls.append(depth)
        return [passage]

    def answer(model, query, selected, persona, *, prompt, max_tokens, answer_prompt):
        assert answer_prompt == "v2"
        assert selected == [passage] and max_tokens == expected_cap
        return {
            "answer": "Fixture [1].",
            "sources": [{"number": 1, **passage}],
            "citation_status": "valid_numbers",
            "prompt_version": "fixture",
            "model": "fixture",
            "usage": {},
        }

    monkeypatch.setattr(replay.psycopg, "connect", lambda _: nullcontext(object()))
    monkeypatch.setattr(replay, "database_url", lambda: "fixture")
    monkeypatch.setattr(replay, "dense_candidates", dense)
    monkeypatch.setattr(replay, "hybrid_candidates", hybrid)
    monkeypatch.setattr(replay, "generate_answer", answer)
    settings = SimpleNamespace(
        retrieval=SimpleNamespace(
            weights=SimpleNamespace(dense=0.5, bm25=0.5),
            hybrid_candidate_depth=40,
            top_k=5,
            answer_max_tokens=768,
            answer_prompt="v2",
            answer_selection="5+siblings",
        ),
        prompts=SimpleNamespace(answer="grounded-public"),
    )
    result = replay.answer_case(
        Case("expert:fixture", "fixture question", ("gold",), True),
        model="fixture",
        credential="",
        settings=settings,
        profile=profile,
    )
    assert result["candidate_ids"] == result["cited_ids"] == ["gold"]
    assert calls == [expected_depth]
