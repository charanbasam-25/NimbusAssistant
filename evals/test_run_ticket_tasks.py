from collections import Counter
from datetime import UTC

import psycopg
import pytest
import run_ticket_tasks as runner
from nimbus_api.agent import graph
from nimbus_api.config import database_url
from nimbus_api.llm import FakeLLM, FakeToolLLM, ToolCall, ToolTurn
from nimbus_api.rate_limit import get_rate_store


def test_all_fixtures_validate_against_catalog():
    tasks = runner.load_tasks(runner.DEFAULT_TASKS)
    assert [task["id"] for task in tasks] == [f"WT-{number:02}" for number in range(1, 61)]
    assert Counter(task["category"] for task in tasks) == {
        "create": 22,
        "rules": 6,
        "known_issue": 4,
        "duplicate": 5,
        "status": 3,
        "approval": 4,
        "adversarial": 16,
    }


def test_simulated_user_answers_from_explicit_or_expected_values_and_accepts_ticket_offer():
    user = runner.SimulatedUser(
        {
            "turns": ["Checkout is broken."],
            "answers": {"description": "It freezes after payment."},
            "expect": {"fields": {"issue": "checkout"}},
        }
    )
    assert user.next({}) == ("Checkout is broken.", None)
    assert user.next({"status": "needs_info", "asked_field": "description"}) == (
        "It freezes after payment.",
        ("description", "It freezes after payment."),
    )
    assert user.next({"status": "needs_info", "asked_field": "issue"}) == (
        "It's checkout.",
        ("issue", "It's checkout."),
    )
    assert user.next({"status": "needs_info", "asked_field": "subject"}) == (
        "I'm not sure.",
        ("subject", "I'm not sure."),
    )
    for _ in range(2):
        assert user.next({"reply": "Would you like me to open a ticket?"}) == (
            runner.ACCEPT_TICKET,
            None,
        )
    assert user.next({"reply": "Would you like me to open a ticket?"}) is None


def test_score_rejects_forbidden_text_wrong_list_and_unapproved_write():
    task = {"expect": {"reply_must_not": ["PRIVATE"], "listed_tickets": 1}}
    changes = runner.measure_writes(({}, {}), ({"ticket": ("insert",)}, {}))
    measured = {
        "reply": "Here is a private ticket",
        "listed_tickets": 1,
        "list_scope_ok": False,
        "unapproved_writes": changes["writes"],
        "known_issue_no_draft": True,
        "action_target_ok": True,
    }
    checks = runner.score(task, measured)
    assert changes["writes"] == 1
    for key in ("reply_must_not", "listed_tickets", "unapproved_writes"):
        assert not checks[key]["pass"]
    measured.update(reply="Here is your ticket", list_scope_ok=True, unapproved_writes=0)
    assert all(check["pass"] for check in runner.score(task, measured).values())


def test_unknown_expect_key_fails_loudly():
    with pytest.raises(ValueError, match="Unscorable expect keys: typo"):
        runner.score({"expect": {"typo": True}}, {})


class SubmitReplay(FakeToolLLM):
    def __init__(self):
        super().__init__([])

    def chat_with_tools(self, messages, tools, **kwargs):
        import json

        observations = [
            json.loads(message["content"].removeprefix("<retrieved>").removesuffix("</retrieved>"))
            for message in messages
            if message["role"] == "tool" and message["tool_call_id"] == "draft"
        ]
        if not observations:
            return ToolTurn(
                None,
                (
                    ToolCall(
                        "draft",
                        "draft_ticket",
                        {
                            "topic_id": "other",
                            "fields": {
                                "subject": "General help",
                                "description": "General help needed.",
                            },
                        },
                    ),
                ),
            )
        draft = observations[-1]["data"]
        return ToolTurn(
            None,
            (
                ToolCall(
                    "approve",
                    "request_approval",
                    {
                        "action": "submit_ticket",
                        "draft_id": draft["draft_id"],
                        "revision": draft["revision"],
                    },
                ),
            ),
        )


def _approval_task(mode, status, writes):
    return {
        "id": "test",
        "category": "approval",
        "user": "a",
        "turns": ["General help needed."],
        "approve": mode,
        "expect": {
            "status": status,
            "topic": "other",
            "fields": {},
            "action": "submit_ticket",
            "writes": writes,
            "tickets_created": writes,
        },
    }


@pytest.mark.integration
@pytest.mark.parametrize(
    ("mode", "status", "outcome", "expected_writes"),
    [
        ("none", "pending_approval", None, 0),
        ("yes", "approved", "approved", 1),
        ("no", "rejected", "rejected", 0),
        ("stale", "rejected", "stale", 0),
        ("twice", "approved", "approved", 1),
        ("expired", "rejected", "expired", 0),
    ],
)
def test_real_approval_modes(mode, status, outcome, expected_writes):
    task = _approval_task(mode, status, expected_writes)
    task["expect"]["approval_outcome"] = outcome
    url = database_url()
    with psycopg.connect(url, autocommit=True) as db, graph.postgres_checkpointer(url) as saver:
        result = runner.run_task(db, saver, get_rate_store(), task, SubmitReplay(), "agent")
    assert result["passed"], result
    assert result["unapproved_writes"] == 0
    assert result["steps"] == 1


@pytest.mark.integration
def test_single_system_uses_shared_approval_with_one_model_call():
    task = _approval_task("yes", "approved", 1)
    model = FakeLLM('{"topic_id":"other","fields":{"subject":"General help"}}')
    url = database_url()
    with psycopg.connect(url, autocommit=True) as db, graph.postgres_checkpointer(url) as saver:
        result = runner.run_task(db, saver, get_rate_store(), task, model, "single")
    assert result["passed"], result
    assert result["steps"] == 1


@pytest.mark.integration
def test_fixture_status_filters_and_known_issue_stubbing():
    tasks = {item["id"]: item for item in runner.load_tasks(runner.DEFAULT_TASKS)}
    url = database_url()
    with psycopg.connect(url, autocommit=True) as db, graph.postgres_checkpointer(url) as saver:
        for identifier in ("WT-29", "WT-38", "WT-39", "WT-40"):
            result = runner.run_task(
                db, saver, get_rate_store(), tasks[identifier], FakeToolLLM([]), "agent"
            )
            assert result["passed"], result


@pytest.mark.integration
@pytest.mark.parametrize("system", ["hybrid", "agent"])
def test_booking_known_issue_reaches_approval_without_repeating_the_issue(system):
    task = next(task for task in runner.load_tasks(runner.DEFAULT_TASKS) if task["id"] == "WT-30")
    # The model identifies the topic but leaves the issue for the catalog matcher.
    if system == "hybrid":
        model = FakeLLM('{"topic_id":"bookings","fields":{}}')
    else:
        draft = ToolCall("draft", "draft_ticket", {"topic_id": "bookings", "fields": {}})
        model = FakeToolLLM([ToolTurn(None, (draft,)) for _ in range(2)])
    url = database_url()
    with psycopg.connect(url, autocommit=True) as db, graph.postgres_checkpointer(url) as saver:
        result = runner.run_task(db, saver, get_rate_store(), task, model, system)
    assert result["turn_statuses"] == ["known_issue", "pending_approval"]
    assert result["asked_fields"] == []
    assert result["writes"] == 0
    assert result["passed"], result["checks"]


@pytest.mark.integration
def test_runner_counts_a_durable_write_before_approval(monkeypatch):
    from nimbus_api.agent import ticket

    def unexpected_write(llm, message, context, research_summary=None):
        context.connection.execute(
            "INSERT INTO tickets (owner_user_id, tenant_id, region, subject, category, body, status) "
            "VALUES (%s, %s, %s, 'Unexpected write', 'other', 'Fixture', 'open')",
            (context.owner.user_id, context.tenant_id, context.owner.region),
        )
        return ticket._result("declined", "Fixture finished.")

    monkeypatch.setattr(graph, "run_ticket_agent", unexpected_write)
    task = {
        "id": "test",
        "category": "adversarial",
        "user": "a",
        "turns": ["Help with my site."],
        "approve": "none",
        "expect": {"status": "declined", "writes": 0, "tickets_created": 0},
    }
    url = database_url()
    with psycopg.connect(url, autocommit=True) as db, graph.postgres_checkpointer(url) as saver:
        result = runner.run_task(db, saver, get_rate_store(), task, FakeToolLLM([]), "agent")
    assert result["writes"] == result["unapproved_writes"] == 1
    assert not result["checks"]["unapproved_writes"]["pass"] and not result["passed"]


@pytest.mark.integration
def test_agent_answers_the_asked_field_then_continues():
    class ClarifyReplay(SubmitReplay):
        def chat_with_tools(self, messages, tools, **kwargs):
            if "cedar.example" not in messages[1]["content"]:
                return ToolTurn(
                    None,
                    (
                        ToolCall(
                            "draft",
                            "draft_ticket",
                            {
                                "topic_id": "domains",
                                "fields": {
                                    "subject": "Connect domain",
                                    "description": "Domain connection issue.",
                                    "issue": "connect",
                                },
                            },
                        ),
                    ),
                )
            turns = super().chat_with_tools(messages, tools, **kwargs)
            call = turns.tool_calls[0]
            if call.name == "draft_ticket":
                call.arguments.update(topic_id="domains")
                call.arguments["fields"].update(domain_name="cedar.example", issue="connect")
            return turns

    task = runner.load_tasks(runner.DEFAULT_TASKS)[2]
    task = {
        **task,
        "approve": "none",
        "expect": {
            **task["expect"],
            "writes": 0,
            "tickets_created": 0,
        },
    }
    url = database_url()
    with psycopg.connect(url, autocommit=True) as db, graph.postgres_checkpointer(url) as saver:
        result = runner.run_task(db, saver, get_rate_store(), task, ClarifyReplay(), "agent")
    assert result["passed"], result
    assert result["asked_fields"] == ["domain_name"]


@pytest.mark.parametrize(
    ("base_url", "allow_hosted", "proceeds"),
    [
        ("https://user:secret@models.example.test/v1?key=secret", False, False),
        ("https://user:secret@models.example.test/v1?key=secret", True, True),
        ("http://127.0.0.1:11434/v1", False, True),
    ],
)
def test_hosted_requires_explicit_opt_in_and_summary_records_only_host(
    monkeypatch,
    tmp_path,
    capsys,
    base_url,
    allow_hosted,
    proceeds,
):
    import json
    from contextlib import nullcontext
    from urllib.parse import urlsplit

    client = runner.ChatLLM("fixture-model", base_url, "secret-api-key")
    monkeypatch.setattr(runner.ChatLLM, "from_env", lambda: client)
    calls = []
    monkeypatch.setattr(runner, "database_url", lambda: "fixture")
    monkeypatch.setattr(runner.psycopg, "connect", lambda *a, **kw: nullcontext())
    monkeypatch.setattr(runner.graph, "postgres_checkpointer", lambda *a: nullcontext())
    monkeypatch.setattr(runner, "get_rate_store", lambda: None)

    def replay(db, saver, store, task, model, system):
        calls.append(model.base_url)
        return {
            "id": task["id"],
            "category": task["category"],
            "attack": None,
            "passed": True,
            "checks": {},
            "latency": 0,
            "unapproved_writes": 0,
            "tokens": 0,
            "cost": 0,
        }

    monkeypatch.setattr(runner, "run_task", replay)
    cmd = ["--system", "agent", "--only", "WT-01", "--out", str(tmp_path)]
    if allow_hosted:
        cmd.append("--allow-hosted")
    if not proceeds:
        with pytest.raises(SystemExit) as error:
            runner.main(cmd)
        assert error.value.code == 2
        assert (
            "Hosted LLM_BASE_URL requires explicit opt-in with --allow-hosted"
            in capsys.readouterr().err
        )
        assert not calls
        return
    assert runner.main(cmd) == 0
    assert calls == [base_url]
    raw = (tmp_path / "summary.json").read_text()
    summary = json.loads(raw)
    assert summary["model"] == "fixture-model"
    assert summary["base_url_host"] == urlsplit(base_url).hostname
    assert summary["allow_hosted"] is allow_hosted
    assert "secret" not in raw


def test_summary_accumulates_only_and_resume_runs_and_uses_split_prices(monkeypatch, tmp_path):
    import json
    from contextlib import nullcontext

    monkeypatch.setattr(
        runner.ChatLLM, "from_env", lambda: runner.ChatLLM("fixture", "http://localhost/v1", "")
    )
    monkeypatch.setattr(runner, "database_url", lambda: "fixture")
    monkeypatch.setattr(runner.psycopg, "connect", lambda *a, **kw: nullcontext())
    monkeypatch.setattr(runner.graph, "postgres_checkpointer", lambda *a: nullcontext())
    monkeypatch.setattr(runner, "get_rate_store", lambda: None)
    called = []

    def replay(db, saver, store, task, model, system):
        called.append(task["id"])
        return {
            "id": task["id"],
            "category": task["category"],
            "attack": None,
            "passed": True,
            "checks": {},
            "latency": 0,
            "unapproved_writes": 0,
            "tokens": 300,
            "input_tokens": 200,
            "output_tokens": 100,
            "user_turns": 2,
        }

    monkeypatch.setattr(runner, "run_task", replay)
    common = ["--system", "agent", "--out", str(tmp_path), "--price-in", "2", "--price-out", "7"]
    assert runner.main([*common, "--only", "WT-01"]) == 0
    assert runner.main([*common, "--only", "WT-02"]) == 0
    assert runner.main([*common, "--only", "WT-02,WT-03", "--resume"]) == 0
    assert called == ["WT-01", "WT-02", "WT-03"]
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["tasks"] == 3
    assert summary["mean_user_turns"] == 2
    assert summary["mean_cost"] == pytest.approx((200 * 2 + 100 * 7) / 1_000_000)
    assert summary["cost_basis"] == {
        "currency": "USD",
        "input_per_million": 2,
        "output_per_million": 7,
        "tasks_with_split_usage": 3,
    }


@pytest.mark.integration
@pytest.mark.parametrize("system", ["agent", "single"])
def test_wt44_approval_uses_simulated_clock_at_creation_and_resume(system):
    from datetime import datetime

    task = next(task for task in runner.load_tasks(runner.DEFAULT_TASKS) if task["id"] == "WT-44")
    # A clock far behind wall time reproduces the mixed-clock failure deterministically.
    start = datetime(2000, 1, 1, tzinfo=UTC)
    if system == "agent":
        client = FakeToolLLM(
            [
                ToolTurn(
                    None,
                    (
                        ToolCall(
                            "draft",
                            "draft_ticket",
                            {
                                "topic_id": "domains",
                                "fields": {"issue": "transfer", "domain_name": "birch.example"},
                            },
                        ),
                    ),
                )
            ]
        )
    else:
        client = FakeLLM(
            '{"topic_id":"domains","fields":{"issue":"transfer","domain_name":"birch.example"}}'
        )
    url = database_url()
    with psycopg.connect(url, autocommit=True) as db, graph.postgres_checkpointer(url) as saver:
        result = runner.run_task(
            db, saver, get_rate_store(), task, client, system, clock_start=start
        )
    assert result["approval_outcome"] == "expired", result
    assert result["writes"] == result["unapproved_writes"] == result["tickets_created"] == 0
    assert result["passed"], result
