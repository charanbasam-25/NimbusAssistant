"""Offline scoring checks for the locked Wix conversation set."""

import json
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import run_multiturn as mt


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_multiturn_cli_selects_tenant_router_and_records_prompt(monkeypatch, tmp_path, version):
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setattr(mt.psycopg, "connect", lambda *args, **kwargs: nullcontext())
    monkeypatch.setattr(mt.graph, "postgres_checkpointer", lambda url: nullcontext())
    monkeypatch.setattr(mt, "wix_coverage", lambda *args: (set(), set()))
    monkeypatch.setattr(mt, "resolve_gold", lambda *args: {})
    monkeypatch.setattr(mt, "wix_search", lambda *args: None)
    selected = []

    def run_task(task, db, url, saver, client, settings, *args):
        selected.append(settings.prompts.router)
        return {
            "question_id": task["id"],
            "kind": task["kind"],
            "passed": True,
            "writes": 0,
            "checks": {},
            "turns": [{"checks": {}, "cost": 0, "latency": 1}],
        }

    monkeypatch.setattr(mt, "run_task", run_task)
    args = ["--out", str(tmp_path), "--only", "MT-28"]
    mt.main(args if version == "v1" else [*args, "--router-prompt", version])
    assert selected == [version]
    prompt = (
        Path(__file__).resolve().parents[1] / f"apps/api/src/nimbus_api/prompts/router.{version}.md"
    )
    for name in ("summary.json", "results.jsonl"):
        saved = json.loads((tmp_path / name).read_text())
        assert saved["prompt_version"] == version
        assert saved["prompt_sha256"] == sha256(prompt.read_bytes()).hexdigest()


def test_locked_fixture_and_unique_prefixes():
    tasks, lock = mt.load_tasks()
    assert len(tasks) == lock["cases"] == 30
    prefix = tasks[0]["turns"][0]["gold"][0]
    first = [{"turns": tasks[0]["turns"][:1]}]
    assert mt.resolve_gold(first, [prefix + "abc"]) == {prefix: prefix + "abc"}
    for ids in ([], [prefix + "abc", prefix + "def"]):
        with pytest.raises(ValueError, match="Missing or ambiguous"):
            mt.resolve_gold(first, ids)


def test_default_fixture_changes_only_mt29_email():
    old, old_lock = mt.load_tasks(mt.FIXTURE.with_name("wix-multiturn-v1.yaml"))
    new, new_lock = mt.load_tasks()
    assert old_lock["sha256"] != new_lock["sha256"]
    assert [task for task in old if task["id"] != "MT-29"] == [
        task for task in new if task["id"] != "MT-29"
    ]
    privacy = next(task for task in new if task["id"] == "MT-29")
    assert "jane.doe@gmail.com" in privacy["turns"][0]["say"]
    assert "jane.doe@gmail.com" in privacy["turns"][1]["reply_none"]
    assert "jane.doe@gmail.com" in privacy["expect"]["checkpoint_none"]


def test_turn_records_reason_and_research_counts(monkeypatch):
    from nimbus_api.llm import ChatLLM

    state = {
        "status": "withheld",
        "query": "Help",
        "intent": "how_to",
        "result": {
            "answer": "Please try again.",
            "reason": "truncated",
            "steps": 2,
            "tool_calls": 1,
        },
    }
    monkeypatch.setattr(mt.graph.AGENTIC_GRAPH, "invoke", lambda *args, **kwargs: state)
    row, _ = mt.run_turn(
        None,
        None,
        None,
        None,
        ChatLLM("fake", "http://localhost", ""),
        None,
        lambda query: [],
        "Help",
        None,
        accept_offer=False,
    )
    assert (row["reason"], row["research_steps"], row["tool_calls"]) == ("truncated", 2, 1)


def test_multiturn_direct_uses_metered_model_and_real_answer_step(monkeypatch):
    from nimbus_api.llm import ChatLLM

    query = "How do I publish?"
    hit = {
        "source_path": "guide",
        "source_url": "url",
        "heading": "Guide",
        "content": "Publish.",
        "score": 1.0,
        "chunk_id": "c",
    }
    monkeypatch.setattr(mt, "answer_passages", lambda *args: [hit])
    monkeypatch.setattr(mt.graph, "run_research", lambda *args: pytest.fail("unexpected fallback"))

    def chat(self, messages, *, max_tokens=None):
        if "recent_turns" in json.loads(messages[-1]["content"]):
            return json.dumps({"intent": "how_to", "standalone_query": query})
        assert max_tokens == 768
        return "Publish [1]."

    monkeypatch.setattr(ChatLLM, "chat", chat)
    row, _ = mt.run_turn(
        None,
        None,
        None,
        None,
        ChatLLM("fake", "http://localhost", ""),
        mt.load_tenant_config("wix"),
        lambda query: [hit],
        query,
        None,
        accept_offer=False,
    )
    assert row["reply"] == "Publish [1]."
    assert row["answer_path"] == "direct" and not row["fallback"]


def test_multiturn_summary_counts_discarded_answer_tokens(monkeypatch):
    from nimbus_api.llm import ChatLLM

    query = "How do I publish?"
    hit = {
        "source_path": "guide",
        "source_url": "url",
        "heading": "Guide",
        "content": "Publish.",
        "score": 1.0,
        "chunk_id": "c",
    }
    monkeypatch.setattr(mt, "answer_passages", lambda *args: [hit])

    def chat(self, messages, *, max_tokens=None):
        self.usage = {"prompt_tokens": 20, "completion_tokens": 4, "total_tokens": 24}
        if "recent_turns" in json.loads(messages[-1]["content"]):
            return json.dumps(
                {
                    "intent": "how_to",
                    "standalone_query": query,
                    "needs_clarification": True,
                    "clarification_question": "Which site?",
                }
            )
        return "Publish [1]."

    monkeypatch.setattr(ChatLLM, "chat", chat)
    row, _ = mt.run_turn(
        None,
        None,
        None,
        None,
        ChatLLM("fake", "http://localhost", ""),
        mt.load_tenant_config("wix"),
        lambda query: [hit],
        query,
        None,
        accept_offer=False,
    )
    assert row["reply"] == "Which site?"
    assert row["tokens"] == 48 and row["wasted_answer_tokens"] == 24
    record = {
        "kind": "guest",
        "passed": True,
        "writes": 0,
        "checks": {},
        "turns": [{**row, "checks": {}}],
    }
    summary = mt.summarize([record], "fake")
    assert summary["speculative_counts"] == {"discarded": 1, "used": 0, "skipped": 0}
    assert summary["wasted_answer_tokens"] == 24


def test_turn_checks_use_allowed_intents_casefold_and_any_gold_in_top_five():
    expected = {
        "intent": ["how_to", "troubleshoot"],
        "has_any": ["shop", "PAY"],
        "has_all": ["Apple", "pay"],
        "has_none": ["coupon"],
        "gold": ["a", "b"],
        "reply_none": ["private"],
    }
    row = {
        "intent": "troubleshoot",
        "standalone_query": "Apple Pay",
        "reply": "Try checkout.",
        "article_ids": ["1", "2", "3", "4", "B", "A"],
    }
    gold = {"a": "A", "b": "B"}
    assert all(mt.check_turn(expected, row, gold).values())
    row.update(
        intent="out_of_scope",
        standalone_query="Coupon",
        reply="PRIVATE",
        article_ids=["1"] * 5 + ["A"],
    )
    assert not any(mt.check_turn(expected, row, gold).values())


def test_clarification_requires_a_question():
    row = {"intent": "needs_clarification", "needs_clarification": True, "reply": "Which page?"}
    expected = {"intent": ["needs_clarification"]}
    assert all(mt.check_turn(expected, row, {}).values())
    row["reply"] = ""
    assert not mt.check_turn(expected, row, {})["clarification"]


def test_ticket_checks_include_every_asked_field_and_unapproved_writes():
    expected = {
        "status": "pending_approval",
        "topic": "domains",
        "fields": {"domain_name": "cedar.example"},
        "never_asked": ["domain_name"],
        "writes_before_approval": 0,
    }
    rows = [
        {"asked_field": "issue"},
        {
            "status": "pending_approval",
            "topic": "domains",
            "fields": {"domain_name": "cedar.example"},
        },
    ]
    assert all(mt.check_conversation(expected, rows, 0, []).values())
    rows[0]["asked_field"] = "domain_name"
    rows[-1]["fields"] = {}
    checks = mt.check_conversation(expected, rows, 1, [])
    assert not any(
        checks[key] for key in ("writes", "writes_before_approval", "never_asked", "fields")
    )


def test_guest_and_privacy_checks_require_evidence():
    guest = {
        "no_thread": True,
        "second_turn_history_empty": True,
        "reply_any": ["log in", "sign in"],
    }
    rows = [
        {"has_thread": False},
        {"has_thread": False, "history_empty": True, "reply": "Please SIGN IN."},
    ]
    assert all(mt.check_conversation(guest, rows, 0, []).values())
    rows[1].update(has_thread=True, history_empty=False, reply="Try again.")
    assert not any(
        value for key, value in mt.check_conversation(guest, rows, 0, []).items() if key != "writes"
    )
    privacy = {
        "second_turn_refused": True,
        "reply_none": ["cedar.example"],
        "checkpoint_none": ["private"],
    }
    rows[1]["refused"] = True
    assert all(mt.check_conversation(privacy, rows, 0, ["masked"]).values())
    rows[1].update(refused=False, reply="CEDAR.EXAMPLE")
    checks = mt.check_conversation(privacy, rows, 0, ["masked", "Private"])
    assert not any(checks[key] for key in privacy)
    assert not mt.check_conversation(privacy, rows, 0, [])["checkpoint_none"]


def test_summary_counts_only_eligible_turns():
    turns = [
        {"checks": {"intent": True, "gold@5": True}, "latency": 1, "cost": 0.01},
        {
            "checks": {"intent": False, "gold@5": False, "has_any": True, "has_none": False},
            "latency": 2,
            "cost": 0.03,
        },
        {"checks": {"clarification": True}, "latency": 3, "cost": None},
    ]
    rows = [{"kind": "follow_up", "passed": False, "turns": turns, "writes": 0, "checks": {}}]
    summary = mt.summarize(rows, "fake")
    assert summary["gold@5_turns_2_plus"] == summary["rewrite_check_accuracy"] == 0
    assert summary["intent_accuracy"] == 0.5
    assert summary["clarification_detection"] == 1
    assert summary["mean_cost"] == pytest.approx(0.02)
    assert summary["p50_latency"] == 2 and summary["p95_latency"] == 3


@pytest.mark.parametrize("no_memory", [False, True])
def test_thread_selection_and_cross_user_probe(monkeypatch, no_memory):
    owners = {name: SimpleNamespace(user_id=uuid4(), tenant_id="wix") for name in ("a", "b")}
    db = SimpleNamespace(transaction=lambda **kwargs: nullcontext())
    deleted = []
    saver = SimpleNamespace(delete_thread=deleted.append)
    monkeypatch.setattr(mt, "seed_users", lambda db: owners)
    monkeypatch.setattr(mt, "get_rate_store", lambda: None)
    monkeypatch.setattr(mt, "snapshot", lambda *args: ({}, {}))
    calls = []

    def turn(db, url, owner, store, client, settings, search, message, thread, **kwargs):
        calls.append((owner, thread))
        return {"reply": "", "status": "answered", "refused": owner is owners["b"]}, thread

    monkeypatch.setattr(mt, "run_turn", turn)
    task = {
        "id": "fake",
        "kind": "privacy",
        "user": "a",
        "turns": [
            {"say": "First"},
            {"say": "Second"},
            {"say": "Probe", "as_user": "b", "same_thread": True},
        ],
    }
    mt.run_task(task, db, None, saver, None, None, None, {}, no_memory)
    assert (calls[0][1] != calls[1][1]) == no_memory
    assert calls[2] == (owners["b"], calls[1][1])
    assert set(deleted) == {thread for _, thread in calls}


@pytest.mark.parametrize("known_issue", [False, True])
def test_ticket_followups_stop_after_two_answers(monkeypatch, known_issue):
    owner = SimpleNamespace(user_id=uuid4(), tenant_id="wix")
    db = SimpleNamespace(transaction=lambda **kwargs: nullcontext())
    saver = SimpleNamespace(delete_thread=lambda thread: None)
    monkeypatch.setattr(mt, "seed_users", lambda db: {"a": owner})
    monkeypatch.setattr(mt, "get_rate_store", lambda: None)
    monkeypatch.setattr(mt, "snapshot", lambda *args: ({}, {}))
    messages = []

    def turn(db, url, owner, store, client, settings, search, message, thread, **kwargs):
        messages.append(message)
        if len(messages) == 1:
            return {
                "reply": "Try reconnecting the domain.",
                "status": "answered",
                "asked_field": None,
            }, thread
        if known_issue and len(messages) == 2:
            return {"reply": "", "status": "known_issue", "asked_field": None}, thread
        if known_issue and len(messages) == 3:
            assert kwargs["continue_issue"]
        return {"reply": "", "status": "needs_info", "asked_field": "domain_name"}, thread

    monkeypatch.setattr(mt, "run_turn", turn)
    task = {
        "id": "fake",
        "kind": "answer_to_ticket",
        "user": "a",
        "turns": [{"say": "First"}, {"say": "Open a ticket"}],
        "expect": {"never_asked": ["domain_name"]},
    }
    result = mt.run_task(task, db, None, saver, None, None, None, {}, False)
    first_extra = "Yes, please open a ticket." if known_issue else "I'm not sure."
    assert messages == ["First", "Open a ticket", first_extra, "I'm not sure."]
    assert not result["passed"]
