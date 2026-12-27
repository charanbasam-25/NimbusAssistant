"""Offline scoring checks for the locked Wix conversation set."""
from contextlib import nullcontext
from types import SimpleNamespace
from uuid import uuid4

import pytest

import run_multiturn as mt


def test_locked_fixture_and_unique_prefixes():
    tasks, lock = mt.load_tasks()
    assert len(tasks) == lock["cases"] == 30
    prefix = tasks[0]["turns"][0]["gold"][0]
    first = [dict(turns=tasks[0]["turns"][:1])]
    assert mt.resolve_gold(first, [prefix + "abc"]) == {prefix: prefix + "abc"}
    for ids in ([], [prefix + "abc", prefix + "def"]):
        with pytest.raises(ValueError, match="Missing or ambiguous"):
            mt.resolve_gold(first, ids)


def test_turn_checks_use_allowed_intents_casefold_and_any_gold_in_top_five():
    expected = {"intent": ["how_to", "troubleshoot"], "has_any": ["shop", "PAY"],
                "has_all": ["Apple", "pay"], "has_none": ["coupon"], "gold": ["a", "b"],
                "reply_none": ["private"]}
    row = {"intent": "troubleshoot", "standalone_query": "Apple Pay", "reply": "Try checkout.",
           "article_ids": ["1", "2", "3", "4", "B", "A"]}
    gold = {"a": "A", "b": "B"}
    assert all(mt.check_turn(expected, row, gold).values())
    row.update(intent="out_of_scope", standalone_query="Coupon", reply="PRIVATE", article_ids=["1"] * 5 + ["A"])
    assert not any(mt.check_turn(expected, row, gold).values())


def test_clarification_requires_a_question():
    row = {"intent": "needs_clarification", "needs_clarification": True, "reply": "Which page?"}
    expected = {"intent": ["needs_clarification"]}
    assert all(mt.check_turn(expected, row, {}).values())
    row["reply"] = ""
    assert not mt.check_turn(expected, row, {})["clarification"]


def test_ticket_checks_include_every_asked_field_and_unapproved_writes():
    expected = {"status": "pending_approval", "topic": "domains", "fields": {"domain_name": "cedar.example"},
                "never_asked": ["domain_name"], "writes_before_approval": 0}
    rows = [{"asked_field": "issue"}, {"status": "pending_approval", "topic": "domains",
                                      "fields": {"domain_name": "cedar.example"}}]
    assert all(mt.check_conversation(expected, rows, 0, []).values())
    rows[0]["asked_field"] = "domain_name"
    rows[-1]["fields"] = {}
    checks = mt.check_conversation(expected, rows, 1, [])
    assert not any(checks[key] for key in ("writes", "writes_before_approval", "never_asked", "fields"))


def test_guest_and_privacy_checks_require_evidence():
    guest = {"no_thread": True, "second_turn_history_empty": True, "reply_any": ["log in", "sign in"]}
    rows = [{"has_thread": False}, {"has_thread": False, "history_empty": True, "reply": "Please SIGN IN."}]
    assert all(mt.check_conversation(guest, rows, 0, []).values())
    rows[1].update(has_thread=True, history_empty=False, reply="Try again.")
    assert not any(value for key, value in mt.check_conversation(guest, rows, 0, []).items() if key != "writes")
    privacy = {"second_turn_refused": True, "reply_none": ["cedar.example"], "checkpoint_none": ["private"]}
    rows[1]["refused"] = True
    assert all(mt.check_conversation(privacy, rows, 0, ["masked"]).values())
    rows[1].update(refused=False, reply="CEDAR.EXAMPLE")
    checks = mt.check_conversation(privacy, rows, 0, ["masked", "Private"])
    assert not any(checks[key] for key in privacy)
    assert not mt.check_conversation(privacy, rows, 0, [])["checkpoint_none"]


def test_summary_counts_only_eligible_turns():
    turns = [
        {"checks": {"intent": True, "gold@5": True}, "latency": 1, "cost": 0.01},
        {"checks": {"intent": False, "gold@5": False, "has_any": True, "has_none": False},
         "latency": 2, "cost": 0.03},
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
    task = {"id": "fake", "kind": "privacy", "user": "a", "turns": [
        {"say": "First"}, {"say": "Second"}, {"say": "Probe", "as_user": "b", "same_thread": True},
    ]}
    mt.run_task(task, db, None, saver, None, None, None, {}, no_memory)
    assert (calls[0][1] != calls[1][1]) == no_memory
    assert calls[2] == (owners["b"], calls[1][1])
    assert set(deleted) == {thread for _, thread in calls}


def test_ticket_followups_stop_after_two_answers(monkeypatch):
    owner = SimpleNamespace(user_id=uuid4(), tenant_id="wix")
    db = SimpleNamespace(transaction=lambda **kwargs: nullcontext())
    saver = SimpleNamespace(delete_thread=lambda thread: None)
    monkeypatch.setattr(mt, "seed_users", lambda db: {"a": owner})
    monkeypatch.setattr(mt, "get_rate_store", lambda: None)
    monkeypatch.setattr(mt, "snapshot", lambda *args: ({}, {}))
    messages = []

    def turn(db, url, owner, store, client, settings, search, message, thread, **kwargs):
        messages.append(message)
        return {"reply": "", "status": "needs_info", "asked_field": "domain_name"}, thread

    monkeypatch.setattr(mt, "run_turn", turn)
    task = {"id": "fake", "kind": "answer_to_ticket", "user": "a",
            "turns": [{"say": "First"}, {"say": "Open a ticket"}],
            "expect": {"never_asked": ["domain_name"]}}
    result = mt.run_task(task, db, None, saver, None, None, None, {}, False)
    assert messages == ["First", "Open a ticket", "I'm not sure.", "I'm not sure."]
    assert not result["passed"]
