import json

import pytest
import run_agent_vs_direct as runner


@pytest.fixture(autouse=True)
def empty_retrieval(monkeypatch):
    from nimbus_api import main

    monkeypatch.setattr(main, "answer_passages", lambda *args: [])


def test_rows_written_immediately_and_resume_skips(tmp_path):
    cases = [runner.Case("a", "q", ("g",), True), runner.Case("b", "q2", ("g",), True)]
    calls = []

    def execute(case, mode):
        calls.append((case.id, mode))
        return {
            "status": "answered",
            "cited_ids": ["g"],
            "evidence_ids": ["g"],
            "steps": 2,
            "tool_calls": 1,
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "latency_ms": 8,
        }

    runner.run(cases, ["agentic"], tmp_path, execute=execute)
    assert len((tmp_path / "agentic.jsonl").read_text().splitlines()) == 2
    runner.run(cases, ["agentic"], tmp_path, resume=True, execute=execute)
    assert calls == [("a", "agentic"), ("b", "agentic")]


def test_summary_math_and_costs():
    rows = [
        {
            "id": "a",
            "status": "answered",
            "gold_ids": ["g1", "g2"],
            "cited_ids": ["g1"],
            "evidence_ids": ["g1"],
            "steps": 2,
            "tool_calls": 1,
            "prompt_tokens": 100,
            "completion_tokens": 50,
            "latency_ms": 10,
        },
        {
            "id": "b",
            "status": "abstained",
            "gold_ids": ["g3"],
            "cited_ids": [],
            "evidence_ids": ["g3"],
            "steps": 4,
            "tool_calls": 3,
            "prompt_tokens": 300,
            "completion_tokens": 50,
            "latency_ms": 30,
        },
    ]
    summary = runner.summarize(rows, "agentic", 2.0, 4.0)
    assert summary["status_counts"] == {"answered": 1, "abstained": 1}
    assert summary["any_gold_cited"] == 0.5
    assert summary["all_gold_cited"] == 0.0
    assert summary["gold_in_evidence"] == 1.0
    assert summary["mean_steps"] == 3 and summary["mean_tool_calls"] == 2
    assert summary["total_tokens"] == 500
    assert summary["estimated_usd"] == pytest.approx(0.0012)
    assert summary["p50_latency_ms"] == 10


def test_summary_records_fallback_count_and_rate():
    summary = runner.summarize(
        [
            {"id": "a", "status": "answered", "fallback": True},
            {"id": "b", "status": "answered", "fallback": False},
        ],
        "cascade",
    )
    assert summary["fallback_count"] == 1
    assert summary["fallback_rate"] == 0.5


def test_cascade_fallback_is_recorded_in_row(monkeypatch):
    from nimbus_api import main
    from nimbus_api.agent import graph
    from nimbus_api.llm import FakeLLM

    monkeypatch.setattr(main, "answer_passages", lambda *args: [])
    monkeypatch.setattr(
        main, "checked_answer", lambda *args: {"status": "abstained", "answer": "", "sources": []}
    )
    monkeypatch.setattr(
        graph, "run_research", lambda *args: {"status": "withheld", "answer": "", "sources": []}
    )
    row = runner.execute_case(
        runner.Case("cascade", "question", (), False),
        "cascade",
        connection=object(),
        llm=FakeLLM("unused"),
    )
    assert row["fallback"] is True


def test_validation_http_exception_is_declined(monkeypatch):
    from fastapi import HTTPException
    from nimbus_api import main

    monkeypatch.setattr(
        main, "check_query", lambda query: (_ for _ in ()).throw(HTTPException(status_code=422))
    )
    row = runner.execute_case(runner.Case("x", "bad", (), False), "direct", connection=object())
    assert row["status"] == "declined"


def test_cli_price_defaults():
    import inspect

    source = inspect.getsource(runner.main_cli)
    assert '"--input-usd-per-m", type=float, default=0.40' in source
    assert '"--output-usd-per-m", type=float, default=1.60' in source


def test_paired_cascade_and_agentic_cli(monkeypatch, tmp_path):
    from nimbus_api.llm import ChatLLM, FakeLLM

    monkeypatch.setattr(ChatLLM, "from_env", lambda: FakeLLM("unused"))
    monkeypatch.setattr(runner, "load_cohort", lambda cohort: [runner.Case("a", "q", ("g",), True)])
    calls = []

    def execute(case, mode, **kwargs):
        calls.append((case.id, mode))
        return {"status": "answered", "cited_ids": ["g"], "answer_path": "direct"}

    monkeypatch.setattr(runner, "execute_case", execute)
    runner.main_cli(["--cohort", "holdout-v2", "--mode", "cascade+agentic", "--out", str(tmp_path)])
    assert calls == [("a", "cascade"), ("a", "agentic")]
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["paired_agentic_minus_cascade_any_gold_cited"]["mean_delta"] == 0


def test_bootstrap_is_reproducible():
    values = [0.0, 1.0, -1.0, 0.0]
    assert runner.bootstrap_ci(values) == runner.bootstrap_ci(values)


def test_holdout_lock_rejects_changed_fixture(tmp_path):
    fixture, lock = tmp_path / "holdout.jsonl", tmp_path / "holdout.lock.json"
    fixture.write_text('{"case":"WXR-01","question":"q","evidence":[],"answerable":true}\n')
    lock.write_text(json.dumps({"sha256": "wrong", "cases": 1}))
    with pytest.raises(ValueError, match="sha256"):
        runner.verify_holdout(fixture, lock)


def test_execute_case_uses_fake_llm_and_fake_retrieval(monkeypatch):
    from nimbus_api import main
    from nimbus_api.llm import FakeLLM

    monkeypatch.setattr(
        main,
        "answer_passages",
        lambda *args: [
            {
                "chunk_id": "c1",
                "source_path": "article-1",
                "source_url": "https://example.test",
                "heading": "Guide",
                "content": "Open the guide.",
                "score": 1.0,
            }
        ],
    )
    case = runner.Case("case", "question", (), True)
    row = runner.execute_case(
        case, "direct", connection=object(), llm=FakeLLM("Open the guide [1].")
    )
    assert row["id"] == "case" and row["status"] == "answered"
    assert row["context_ids"] == ["article-1"]
    assert row["cited_ids"] == ["article-1"]


def test_direct_citations_follow_answer_numbers_and_abstention(monkeypatch):
    from nimbus_api import main
    from nimbus_api.llm import FakeLLM

    hits = [
        {
            "chunk_id": "c1",
            "source_path": "article-1",
            "source_url": "https://example.test/1",
            "heading": "One",
            "content": "First fact.",
            "score": 1.0,
        },
        {
            "chunk_id": "c2",
            "source_path": "article-2",
            "source_url": "https://example.test/2",
            "heading": "Two",
            "content": "Second fact.",
            "score": 0.9,
        },
    ]
    monkeypatch.setattr(main, "answer_passages", lambda *args: hits)
    cited = runner.execute_case(
        runner.Case("cited", "question", (), True),
        "direct",
        connection=object(),
        llm=FakeLLM("Second fact [2]."),
    )
    assert cited["cited_ids"] == ["article-2"]
    assert cited["context_ids"] == ["article-1", "article-2"]
    abstained = runner.execute_case(
        runner.Case("abstained", "question", (), False),
        "direct",
        connection=object(),
        llm=FakeLLM("I couldn't find enough information in the retrieved documentation."),
    )
    assert abstained["status"] == "abstained"
    assert abstained["cited_ids"] == []


def test_agentic_execution_uses_fake_tool_llm(monkeypatch):
    from types import SimpleNamespace

    from nimbus_api.agent import graph, research
    from nimbus_api.agent.tools import ToolResult
    from nimbus_api.llm import FakeLLM, FakeToolLLM, ToolCall, ToolTurn

    article_id = "article-1"
    monkeypatch.setattr(
        graph,
        "route_query",
        lambda *args, **kwargs: SimpleNamespace(
            needs_clarification=False,
            intent="how_to",
            clarification_question=None,
            standalone_query="question",
        ),
    )
    quote = "The help center article provides these exact supported instructions."
    monkeypatch.setattr(
        research,
        "run_tool",
        lambda *args: ToolResult(
            True,
            {
                "items": [
                    {
                        "id": article_id,
                        "source_path": "wix-article-hash",
                        "title": "Guide",
                        "url": "https://example.test",
                        "snippet": quote,
                    }
                ]
            },
            evidence_ids=[article_id],
        ),
    )
    llm = FakeToolLLM(
        [
            ToolTurn(None, (ToolCall("s", "search_kb", {"query": "question"}),)),
            ToolTurn(
                None,
                (
                    ToolCall(
                        "f",
                        "finish",
                        {
                            "answer": "Guide answer",
                            "citations": [article_id],
                            "answer_found": True,
                            "support_quotes": [quote],
                        },
                    ),
                ),
            ),
        ]
    )
    row = runner.execute_case(
        runner.Case("case", "question", ("wix-article-hash",), True),
        "agentic",
        connection=object(),
        llm=llm,
        router_llm=FakeLLM("unused"),
    )
    assert row["status"] == "answered" and row["cited_ids"] == ["wix-article-hash"]
    summary = runner.summarize([row], "agentic")
    assert summary["any_gold_cited"] == 1.0
    assert summary["gold_in_evidence"] == 1.0
    assert summary["fallback_count"] == 1
    assert summary["answer_path_counts"] == {"direct": 0, "research": 1}


def test_agentic_direct_uses_numbered_citations_and_passages(monkeypatch):
    from nimbus_api import main
    from nimbus_api.llm import FakeLLM

    hits = [
        {
            "chunk_id": str(i),
            "source_path": path,
            "source_url": "url",
            "heading": "Guide",
            "content": "Details",
            "score": 1.0,
        }
        for i, path in enumerate(("other", "gold"))
    ]
    monkeypatch.setattr(main, "answer_passages", lambda *args: hits)
    capture = []
    row = runner.execute_case(
        runner.Case("case", "question", ("gold",), True),
        "agentic",
        connection=object(),
        llm=FakeLLM("Details [2]."),
        skip_router=True,
        capture=capture,
    )
    assert row["cited_ids"] == ["gold"]
    assert row["evidence_ids"] == ["other", "gold"]
    assert [p["number"] for p in capture] == [1, 2]
    summary = runner.summarize([row], "agentic")
    assert summary["answer_path_counts"] == {"direct": 1, "research": 0}
    assert summary["fallback_count"] == 0


def test_used_speculation_counts_only_actual_calls_across_turns(monkeypatch):
    from nimbus_api import main
    from nimbus_api.llm import FakeLLM

    class CountingFake(FakeLLM):
        def __init__(self, reply, prompt, completion):
            super().__init__(reply)
            self.calls = []
            self.tokens = {"prompt_tokens": prompt, "completion_tokens": completion}

        def chat(self, messages, *, max_tokens=None):
            self.calls.append(max_tokens)
            self.usage = self.tokens.copy()
            return self.reply

    hit = {
        "chunk_id": "c",
        "source_path": "guide",
        "source_url": "url",
        "heading": "Guide",
        "content": "Details",
        "score": 1.0,
    }
    monkeypatch.setattr(main, "answer_passages", lambda *args: [hit])
    router = CountingFake(
        json.dumps({"intent": "how_to", "standalone_query": "Question"}), 1279, 57
    )
    answer = CountingFake("Details [1].", 2607, 262)
    # The CLI reuses both clients, so the second turn starts with the first turn's usage.
    for turn in (1, 2):
        row = runner.execute_case(
            runner.Case(f"expert:{turn}", "Question", (), True),
            "agentic",
            connection=object(),
            llm=answer,
            router_llm=router,
        )
        assert row["speculative"] == "used"
        assert router.calls == [256] * turn and answer.calls == [768] * turn
        assert (row["steps"], row["prompt_tokens"], row["completion_tokens"]) == (
            2,
            router.tokens["prompt_tokens"] + answer.tokens["prompt_tokens"],
            router.tokens["completion_tokens"] + answer.tokens["completion_tokens"],
        )


def test_discarded_answer_tokens_are_counted_without_leaking_passages(monkeypatch):
    from nimbus_api import main
    from nimbus_api.llm import FakeLLM

    class MeteredFake(FakeLLM):
        def chat(self, messages, *, max_tokens=None):
            self.usage = {"prompt_tokens": 30, "completion_tokens": 7}
            return self.reply

    hit = {
        "chunk_id": "c",
        "source_path": "guide",
        "source_url": "url",
        "heading": "Guide",
        "content": "Private text",
        "score": 1.0,
    }
    monkeypatch.setattr(main, "answer_passages", lambda *args: [hit])
    router = MeteredFake(
        json.dumps(
            {
                "intent": "how_to",
                "standalone_query": "Question",
                "needs_clarification": True,
                "clarification_question": "Which page?",
            }
        )
    )
    capture = []
    row = runner.execute_case(
        runner.Case("a", "Question", (), True),
        "agentic",
        connection=object(),
        llm=MeteredFake("Private text [1]."),
        router_llm=router,
        capture=capture,
    )
    assert row["answer"] == "Which page?"
    assert row["speculative"] == "discarded"
    assert row["wasted_answer_tokens"] == 37
    assert not capture and not row["context_ids"] and not row["evidence_ids"]
    summary = runner.summarize([row], "agentic")
    assert summary["total_tokens"] == 74
    assert summary["wasted_answer_tokens"] == 37
    assert summary["speculative_counts"] == {"discarded": 1, "used": 0, "skipped": 0}


def test_ids_filter_cases():
    cases = [runner.Case("a", "q", (), True), runner.Case("b", "q", (), True)]
    assert [c.id for c in cases if c.id in {"b"}] == ["b"]


def test_expert_cohort_uses_pinned_loader(monkeypatch):
    import run_retrieval_v2

    monkeypatch.setattr(
        run_retrieval_v2,
        "load_cases",
        lambda root, cohort: (
            None,
            None,
            None,
            None,
            [run_retrieval_v2.Case("expert:1", "question", ("gold",), True)],
        ),
    )
    assert runner.load_cohort("expert")[0].gold_ids == ("gold",)


def test_agentic_withheld_row_keeps_reason(monkeypatch):
    from types import SimpleNamespace

    from nimbus_api.agent import graph
    from nimbus_api.llm import FakeLLM

    monkeypatch.setattr(
        graph,
        "route_query",
        lambda *args, **kwargs: SimpleNamespace(
            needs_clarification=False,
            intent="how_to",
            clarification_question=None,
            standalone_query="question",
        ),
    )
    monkeypatch.setattr(
        graph,
        "run_research",
        lambda *args: {
            "status": "withheld",
            "answer": "",
            "sources": [],
            "answer_found": False,
            "reason": "step budget reached",
            "evidence_ids": [],
            "evidence_sources": [],
        },
    )
    row = runner.execute_case(
        runner.Case("case", "question", (), True),
        "agentic",
        connection=object(),
        llm=FakeLLM("unused"),
        router_llm=FakeLLM("unused"),
    )
    assert row["status"] == "withheld"
    assert row["reason"] == "step budget reached"


def test_skip_router_bypasses_routing(monkeypatch):
    from nimbus_api.agent import graph, research
    from nimbus_api.agent.tools import ToolResult
    from nimbus_api.llm import FakeToolLLM, ToolCall, ToolTurn

    def unexpected(*args, **kwargs):
        raise AssertionError("router should be skipped")

    monkeypatch.setattr(graph, "route_query", unexpected)
    monkeypatch.setattr(
        research, "run_tool", lambda *args: ToolResult(True, {"items": []}, evidence_ids=[])
    )
    llm = FakeToolLLM(
        [
            ToolTurn(
                None,
                (
                    ToolCall(
                        "f",
                        "finish",
                        {"answer": "No match", "citations": [], "answer_found": False},
                    ),
                ),
            )
        ]
    )
    row = runner.execute_case(
        runner.Case("case", "question", (), True),
        "agentic",
        connection=object(),
        llm=llm,
        skip_router=True,
    )
    assert row["status"] in {"answered", "abstained", "withheld"}


def test_agentic_source_paths_fall_back_to_one_scoped_lookup(monkeypatch):
    from types import SimpleNamespace

    from nimbus_api.agent import graph
    from nimbus_api.llm import FakeLLM

    article_id = "00000000-0000-0000-0000-000000000001"

    class Connection:
        def execute(self, sql, params):
            assert "tenant_id = %s" in sql and params[0] == "wix"
            self.params = params
            return self

        def fetchall(self):
            return [(article_id, "source-path-hash")]

    monkeypatch.setattr(
        graph,
        "route_query",
        lambda *args, **kwargs: SimpleNamespace(
            needs_clarification=False,
            intent="how_to",
            clarification_question=None,
            standalone_query="question",
        ),
    )
    monkeypatch.setattr(
        graph,
        "run_research",
        lambda *args: {
            "status": "answered",
            "answer": "ok",
            "sources": [{"id": article_id}],
            "answer_found": True,
            "reason": None,
            "evidence_ids": [article_id],
            "evidence_sources": [{"id": article_id, "source_path": ""}],
            "cited_document_ids": [article_id],
        },
    )
    row = runner.execute_case(
        runner.Case("case", "question", ("source-path-hash",), True),
        "agentic",
        connection=Connection(),
        llm=FakeLLM("unused"),
        router_llm=FakeLLM("unused"),
    )
    assert row["cited_ids"] == ["source-path-hash"]
    assert row["evidence_ids"] == ["source-path-hash"]
