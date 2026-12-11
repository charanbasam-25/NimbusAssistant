import json
import sys
from io import StringIO
from pathlib import Path

import pytest
from nimbus_api.llm import FakeLLM
from run_judge_calibration import (
    EQUIVALENCE_RUBRIC,
    agreement,
    calibration_uncertainty,
    evaluate,
    evidence_digest,
    fresh_split,
    judge,
    load_cases,
    render_review_packet,
    split,
    wilson_interval,
)
from run_judge_calibration import main as judge_cli

RUN = "a" * 32


def test_capstone_public_packet_matches_published_owner_labels():
    root = Path(__file__).resolve().parent
    packet = root / "datasets/capstone-judge"
    development = load_cases(
        packet / "development-owner-labels.jsonl", packet / "inputs"
    )
    heldout = load_cases(packet / "heldout-owner-labels.jsonl", packet / "inputs")
    assert len(development) == 62
    assert len(heldout) == 28
    results = json.loads((root / "reports/capstone-judge-evidence.json").read_text())[
        "rows"
    ]
    assert [
        (row["question_id"], row["split"], row["reference"])
        for row in fresh_split(development, heldout)
    ] == [(row["question_id"], row["split"], row["reference"]) for row in results]


def test_render_labeled_capstone_packet_without_a_model(monkeypatch, tmp_path):
    packet = Path(__file__).resolve().parent / "datasets/capstone-judge"
    output = tmp_path / "owner-packet.md"
    monkeypatch.delenv("JUDGE_MODEL", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_judge_calibration.py",
            str(packet / "heldout-owner-labels.jsonl"),
            "--traces-dir",
            str(packet / "inputs"),
            "--render-labeled-packet",
            "--output",
            str(output),
        ],
    )
    judge_cli()
    assert sum(line.startswith("## ") for line in output.read_text().splitlines()) == 28


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return path


def test_load_labels_keeps_provenance_out_of_prompt_and_groups_variants(tmp_path):
    row = {
        "id": "question",
        "query": "Fixture question",
        "status": "answered",
        "answer": "Fixture answer [1]",
        "model": "generator",
        "sources": [{"number": 1, "content": "Fixture evidence"}],
    }
    labels = []
    for run in (RUN, "b" * 32):
        write_jsonl(tmp_path / f"answer-api-{run}.jsonl", [row])
        labels.append(
            {
                "trace_id": f"{run}/question",
                "question_id": "question",
                "criterion": "faithfulness",
                "review_source": "owner-confirmed",
                "human_label": "pass",
                "notes": "Private reference rationale",
            }
        )
    path = write_jsonl(tmp_path / "labels.jsonl", labels)
    cases = load_cases(path, tmp_path)
    assert {case["split"] for case in cases} == {split("question")}
    assert set(cases[0]["payload"]) == {"question", "answer", "passages"}
    with pytest.raises(ValueError, match="incompatible label"):
        load_cases(path, tmp_path, pilot=True)
    write_jsonl(path, [*labels, labels[0]])
    with pytest.raises(ValueError, match="Duplicate"):
        load_cases(path, tmp_path)
    pending = {**labels[0], "human_label": None, "review_source": None}
    write_jsonl(path, [pending])
    with pytest.raises(ValueError, match="incompatible label"):
        load_cases(path, tmp_path)
    rendered = StringIO()
    render_review_packet(load_cases(path, tmp_path, review_packet=True), rendered)
    assert "Fixture evidence" in rendered.getvalue()
    assert "Private reference rationale" not in rendered.getvalue()
    write_jsonl(path, labels)
    write_jsonl(tmp_path / f"answer-api-{RUN}.jsonl", [{**row, "status": "withheld"}])
    with pytest.raises(ValueError, match="substantive answer"):
        load_cases(path, tmp_path)
    labels[0]["evidence_sha256"] = evidence_digest(row)
    write_jsonl(path, labels)
    with pytest.raises(ValueError, match="evidence changed"):
        load_cases(path, tmp_path)


@pytest.mark.parametrize(
    "reply", ['{"label":"unknown","reason":"x"}', '{"label":"pass"}', "[]"]
)
def test_invalid_judge_response_is_rejected(reply):
    with pytest.raises(ValueError, match="Invalid judge claim audit"):
        judge(FakeLLM(reply), {"answer": "Claim [1]", "passages": [{"number": 1}]})


def test_judge_requires_numbered_citations_and_only_sees_cited_passages():
    class Judge:
        def chat(self, messages):
            assert json.loads(messages[-1]["content"])["passages"] == [{"number": 1}]
            return (
                '{"claims":[{"claim":"Claim","status":"supported","reason":"Cited"}]}'
            )

    passages = [{"number": 1}, {"number": 2}]
    assert judge(Judge(), {"answer": "Claim [1]", "passages": passages})[0] == "pass"
    assert judge(Judge(), {"answer": "Claim", "passages": passages})[0] == "fail"
    assert judge(Judge(), {"answer": "Claim [1][3]", "passages": passages})[0] == "fail"


def test_one_unsupported_secondary_claim_fails_the_whole_answer():
    payload = {"answer": "Two claims [1]", "passages": [{"number": 1}]}
    audit = {
        "claims": [
            {"claim": "First", "status": "supported", "reason": "A matching rule"},
            {
                "claim": "Second",
                "status": "unsupported",
                "reason": "An extra guarantee",
            },
        ]
    }
    assert judge(FakeLLM(json.dumps(audit)), payload) == (
        "fail",
        "Second — An extra guarantee",
    )


def test_equivalent_code_guidance_is_opt_in_and_uses_the_same_claim_checks():
    prompts = []

    class RecordingJudge:
        def chat(self, messages):
            prompts.append(messages[0]["content"])
            return (
                '{"claims":[{"claim":"The update retains other fields",'
                '"status":"unsupported","reason":"The answer drops the spread"}]}'
            )

    payload = {
        "answer": "Claim [1]",
        "passages": [{"number": 1, "text": "Use spread."}],
    }
    assert judge(RecordingJudge(), payload)[0] == "fail"
    assert judge(RecordingJudge(), payload, rubric=EQUIVALENCE_RUBRIC)[0] == "fail"
    assert "Evaluate\nordinary language and DOM syntax" not in prompts[0]
    assert "Evaluate\nordinary language and DOM syntax" in prompts[1]
    assert "the question or answer code for values and bindings" in prompts[1]
    assert (
        judge(
            RecordingJudge(),
            {**payload, "answer": "No citation"},
            rubric=EQUIVALENCE_RUBRIC,
        )[0]
        == "fail"
    )
    assert len(prompts) == 2


def test_fresh_holdout_rejects_reused_question_text_even_with_new_id():
    prior = {"question_id": "old", "payload": {"question": "Same question?"}}
    other = {"question_id": "new", "payload": {"question": "Different question?"}}
    assert [row["split"] for row in fresh_split([prior], [other])] == [
        "development",
        "test",
    ]
    with pytest.raises(ValueError, match="overlap"):
        fresh_split([prior], [{**other, "payload": {"question": " same QUESTION? "}}])


def test_agreement_keeps_false_passes_separate_from_false_failures():
    rows = [
        {"reference": reference, "judge_label": label}
        for reference, label in [("pass", "pass"), ("fail", "fail"), ("fail", "pass")]
    ]
    assert agreement(rows) == {
        "tp": 1,
        "tn": 1,
        "fp": 1,
        "fn": 0,
        "tpr": 1.0,
        "tnr": 0.5,
    }
    assert agreement([])["tnr"] is None


def test_frozen_calibration_reports_wilson_bounds_separately_from_point_gate():
    path = Path(__file__).resolve().parent / "reports/capstone-judge-evidence.json"
    recorded = json.loads(path.read_text())
    result = calibration_uncertainty(recorded["metrics"])
    test = result["confidence_intervals"]["test"]
    assert test["tpr"] == pytest.approx([0.7167, 0.9889], abs=0.0001)
    assert test["tnr"] == pytest.approx([0.7575, 1.0], abs=0.0001)
    assert result["gate_evaluation"]["basis"] == "point_estimates"
    assert not result["gate_evaluation"]["heldout_lower_bounds_clear_threshold"]
    assert recorded["gate_passed"]
    assert wilson_interval(0, 0) is None
    assert wilson_interval(0, 10)[0] == 0
    for key, value in result.items():
        assert recorded[key] == value


def test_gate_requires_owner_review_and_both_rates():
    class Judge:
        model = "judge"

        def chat(self, messages):
            assert "reference" not in messages[-1]["content"]
            label = json.loads(messages[-1]["content"])["answer"].split()[0]
            status = "supported" if label == "pass" else "unsupported"
            return json.dumps(
                {"claims": [{"claim": label, "status": status, "reason": "Fixture"}]}
            )

    cases = [
        {
            "generator": "generator",
            "split": "test" if index % 2 else "development",
            "reference": label,
            "payload": {"answer": f"{label} [1]", "passages": [{"number": 1}]},
        }
        for index in range(50)
        for label in ["pass" if index % 4 < 2 else "fail"]
    ]
    good = evaluate(Judge(), cases, observed_pass_rate=0.7)
    assert good["gate_passed"]
    assert good["confidence_intervals"]["test"]["tpr"][1] == pytest.approx(1)
    assert good["bias_corrected_pass_rate"] == pytest.approx(0.7)
    assert not evaluate(Judge(), cases[:20])["gate_passed"]
    assert not evaluate(Judge(), cases, pilot=True)["gate_passed"]
    bad = [
        {**case, "payload": {**case["payload"], "answer": "pass [1]"}} for case in cases
    ]
    report = evaluate(Judge(), bad, observed_pass_rate=0.7)
    assert not report["gate_passed"]
    assert "bias_corrected_pass_rate" not in report
    with pytest.raises(ValueError, match="different"):
        evaluate(Judge(), [{**cases[0], "generator": "judge"}])
