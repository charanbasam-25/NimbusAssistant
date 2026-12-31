import json

import pytest
import run_agent_vs_direct as runner
import run_claim_audit as audit


def test_guard_and_private_capture(tmp_path, monkeypatch):
    from nimbus_api import main
    from nimbus_api.llm import FakeLLM
    from nimbus_api.pii import mask_pii

    monkeypatch.setattr(runner, "ROOT", tmp_path)
    traces = tmp_path / "evals/traces"
    traces.mkdir(parents=True)
    (traces / "link").symlink_to(tmp_path)
    for path in (tmp_path / "public.jsonl", traces / "../x", traces / "link/x", traces):
        with pytest.raises(ValueError):
            runner.passage_path(path)

    content = "Contact reader@example.test for help."
    monkeypatch.setattr(
        main,
        "answer_passages",
        lambda *args: [
            {
                "chunk_id": "c1",
                "source_path": "guide",
                "source_url": "https://example.test",
                "heading": "Guide",
                "content": content,
                "score": 1.0,
            }
        ],
    )

    def execute(case, mode, **kwargs):
        return runner.execute_case(
            case, mode, connection=object(), llm=FakeLLM("Get help [1]."), **kwargs
        )

    path = traces / "nested/private.jsonl"
    out = tmp_path / "report"
    cases = [runner.Case("a", "Help?", (), True)]
    for resume in (False, True):
        runner.run(cases, ["cascade"], out, execute=execute, save_passages=path, resume=resume)
    assert path.stat().st_mode & 0o777 == 0o600
    assert json.loads(path.read_text()) == {
        "id": "a",
        "mode": "cascade",
        "status": "answered",
        "question": "Help?",
        "answer": "Get help [1].",
        "passages": [
            {
                "number": 1,
                "chunk_id": "c1",
                "source_path": "guide",
                "content": mask_pii(content).text,
            }
        ],
    }
    assert "passages" not in (out / "cascade.jsonl").read_text()


def test_article_citations_use_observed_excerpts():
    data = {
        "data": {
            "items": [
                {"id": "a", "source_path": "one", "snippet": "first"},
                {"id": "b", "source_path": "two", "snippet": "second"},
            ]
        }
    }
    raw = json.dumps(data)
    messages = [
        {"role": "tool", "content": "<retrieved>" + raw[: raw.index("second") + 3] + "</retrieved>"}
    ]
    passages = runner.research_passages(messages)
    assert audit.cited_passages({"passages": passages, "cited_article_ids": ["b"]}) == [
        {"number": 2, "text": "sec"}
    ]


def test_audit_reports_and_resume(tmp_path):
    calls = []
    evidence = "private passage text"
    supported = {"claim": "Open the guide", "status": "supported", "reason": evidence}
    unsupported = {"claim": "It is free", "status": "unsupported", "reason": "No price given"}
    responses = {
        "a": json.dumps({"claims": [supported]}),
        "b": json.dumps({"claims": [supported, unsupported]}),
        "c": '{"claims":[]}',
        "d": "malformed",
    }

    class FakeJudge:
        def __init__(self):
            self.usage = {"prompt_tokens": 100, "completion_tokens": 10, "cached_prompt_tokens": 20}

        def chat(self, messages):
            calls.append(messages)
            question = json.loads(messages[1]["content"])["question"]
            if question == "e":
                raise RuntimeError(evidence)
            return responses[question]

    cases = [
        {
            "id": key,
            "question": key,
            "answer": "Open [2] [2] and use x[1].",
            "status": "withheld" if key == "f" else "answered",
            "passages": [
                {"number": 1, "content": "uncited secret"},
                {"number": 2, "content": evidence},
            ],
        }
        for key in "abcdef"
    ]
    path = tmp_path / "private.jsonl"
    path.write_text("".join(json.dumps(c) + "\n" for c in cases))
    labels = tmp_path / "labels.csv"
    labels.write_text("case,owner_label\na,PASS\nb,PASS\nc,PASS\nf,FAIL\n")
    out = tmp_path / "report"
    summary = audit.run(path, out, FakeJudge, owner_labels=labels)
    assert len(calls) == 5
    for messages in calls:
        assert messages[0]["content"] == audit.QUOTED_MEANING_AUDIT
        assert json.loads(messages[1]["content"])["passages"] == [{"number": 2, "text": evidence}]
    assert summary["answered"] == 5 and summary["judged"] == 2
    assert summary["invalid_verdicts"] == 3
    assert [r["id"] for r in summary["invalid_cases"]] == ["c", "d", "e"]
    assert summary["total_claims"] == 3 and summary["claim_support_rate"] == 2 / 3
    assert summary["answers_all_supported"] == summary["answers_with_unsupported"] == 1
    assert summary["unsupported"] == [{"id": "b", **unsupported}]
    assert summary["judge_usage"]["total_tokens"] == 550
    input_rate, cached_rate, output_rate = audit.RATES[audit.DEFAULT_MODEL]
    assert summary["judge_usage"]["cost_usd"] == pytest.approx(
        (400 * input_rate + 100 * cached_rate + 50 * output_rate) / 1_000_000
    )
    assert summary["agreement"]["rate"] == 0.5
    for group, metrics in summary["by_split"].items():
        assert metrics["answers_all_supported"] == int(audit.split("a") == group)
        assert metrics["answers_with_unsupported"] == int(audit.split("b") == group)
    for file in out.iterdir():
        assert evidence not in file.read_text() and "uncited secret" not in file.read_text()
    assert audit.run(path, out, FakeJudge, resume=True, owner_labels=labels) == summary
    assert len(calls) == 5
    assert len(audit.read_jsonl(out / "results.jsonl")) == 6


@pytest.mark.parametrize(
    "raw",
    [
        '{"claims":[{}]}',
        '{"claims":null}',
        "[]",
        '{"claims":[{"claim":"a","status":"pass","reason":"x"}]}',
    ],
)
def test_invalid_claim_shapes(raw):
    with pytest.raises(ValueError):
        audit.parse_claims(raw, [])


def test_hosted_requires_opt_in(tmp_path):
    with pytest.raises(SystemExit):
        audit.main(["--passages", "data", "--out", str(tmp_path)])


def test_rejudge_flagged_holdout(tmp_path, monkeypatch):
    monkeypatch.setenv("JUDGE_API_KEY", "test")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "none")
    cases = tmp_path / "cases.jsonl"
    prior = tmp_path / "prior.jsonl"
    labels = tmp_path / "labels.csv"
    cases.write_text(
        "".join(
            json.dumps(
                {
                    "id": key,
                    "question": key,
                    "answer": "Open [1].",
                    "status": "answered",
                    "passages": [{"number": 1, "content": "Open the page."}],
                }
            )
            + "\n"
            for key in "ab"
        )
    )
    prior.write_text(
        '{"id":"a","status":"judged","n_unsupported":0}\n'
        '{"id":"b","status":"judged","n_unsupported":1}\n'
    )
    labels.write_text("case,owner_label\na,PASS\nb,PASS\n")
    out = tmp_path / "report"
    args = [
        "--passages",
        str(cases),
        "--out",
        str(out),
        "--allow-hosted",
        "--prior-results",
        str(prior),
        "--flagged-only",
        "--owner-labels",
        str(labels),
    ]
    with pytest.raises(SystemExit):
        audit.main([*args, "--judge", "unlisted"])

    def chat(self, messages, **options):
        assert self.model == "gpt-5.4-2026-03-05"
        assert json.loads(messages[1]["content"])["question"] == "b"
        return '{"claims":[{"claim":"Open","status":"supported","reason":"Direct instruction"}]}'

    monkeypatch.setattr(audit.ChatLLM, "chat", chat)
    audit.main([*args, "--judge", "gpt-5.4-2026-03-05"])
    summary = json.loads((out / "summary.json").read_text())
    assert summary["model"] == "gpt-5.4-2026-03-05"
    assert summary["reasoning_effort"] == "none"
    assert summary["agreement"]["matches"] == summary["judged"] == 1
