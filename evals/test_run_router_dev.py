"""Offline tests for router replay, scoring and checkpoint compatibility."""

import json
from hashlib import sha256
from pathlib import Path

import pytest
import run_router_dev as dev
from nimbus_api.llm import FakeLLM


def test_locked_splits_and_label_counts():
    examples, lock = dev.load_cases("examples")
    tune, _ = dev.load_cases("tune")
    combined, _ = dev.load_cases("all")
    assert len(examples) == 10 and len(tune) == 26
    assert combined == examples + tune
    assert lock["sha256"] == sha256(dev.FIXTURE.read_bytes()).hexdigest()
    assert sum("intent" in turn for case in tune for turn in case["turns"]) == 29


def test_turn_scoring_uses_allowed_intents_and_case_insensitive_rewrites():
    expected = {
        "intent": ["how_to", "troubleshoot"],
        "clarify": False,
        "has_any": ["plan", "invoice"],
        "has_all": ["core", "refund"],
        "has_none": ["chat"],
    }
    row = {
        "intent": "troubleshoot",
        "needs_clarification": False,
        "standalone_query": "Refund the CORE plan",
    }
    assert all(dev.check_turn(expected, row).values())
    row.update(intent="ticket_status", needs_clarification=True, standalone_query="Core CHAT")
    assert dev.check_turn(expected, row) == {
        "intent": False,
        "clarify": False,
        "has_any": False,
        "has_all": False,
        "has_none": False,
    }
    assert dev.check_turn({"say": "Context only"}, row) == {}


def test_summary_excludes_context_from_scores_and_unlabelled_rewrites():
    records = [
        {
            "kind": "clarify",
            "split": "tune",
            "turns": [
                {"checks": {"intent": True, "clarify": True}, "latency": 1, "cost": 0.01},
                {
                    "checks": {"intent": False, "clarify": True, "has_any": True},
                    "latency": 2,
                    "cost": 0.02,
                },
            ],
        },
        {
            "kind": "switch",
            "split": "examples",
            "turns": [
                {"checks": {}, "latency": 3, "cost": 0.03},
                {
                    "checks": {
                        "intent": True,
                        "clarify": False,
                        "has_all": True,
                        "has_none": False,
                    },
                    "latency": 4,
                    "cost": 0.04,
                },
            ],
        },
    ]
    summary = dev.summarize(records)
    assert summary["labelled_turns"] == 3 and summary["turns"] == 4
    assert summary["pass_rate"] == 1 / 3
    assert summary["intent_accuracy"] == summary["clarify_accuracy"] == 2 / 3
    assert summary["rewrite_accuracy"] == 0.5
    assert summary["by_kind"]["clarify"]["pass_rate"] == 0.5
    assert summary["by_split"]["examples"]["rewrite_accuracy"] == 0
    assert summary["p50_latency"] == 2 and summary["p95_latency"] == 4
    assert summary["total_cost"] == pytest.approx(0.10)


def test_replay_keeps_only_user_turns_and_asked_questions():
    class ScriptedRouter(FakeLLM):
        def chat(self, messages, *, max_tokens=None):
            self.inputs.append(json.loads(messages[-1]["content"]))
            self.usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
            return json.dumps(self.responses.pop(0))

    client = ScriptedRouter("")
    client.inputs = []
    client.responses = [
        {"intent": "how_to", "standalone_query": "First turn"},
        {
            "intent": "how_to",
            "standalone_query": "What about it?",
            "needs_clarification": True,
            "clarification_question": "Which page?",
        },
        {"intent": "troubleshoot", "standalone_query": "The checkout page is broken."},
    ]
    case = {
        "id": "RD-test",
        "kind": "clarify",
        "split": "tune",
        "turns": [
            {"say": "First turn"},
            {"say": "What about it?", "intent": ["needs_clarification"], "clarify": True},
            {
                "say": "The checkout page.",
                "intent": ["troubleshoot"],
                "clarify": False,
                "has_all": ["checkout"],
            },
        ],
    }
    record = dev.replay_case(case, client, "v2")
    assert [item["recent_turns"] for item in client.inputs] == [
        [],
        [{"role": "user", "content": "First turn"}],
        [
            {"role": "user", "content": "First turn"},
            {"role": "user", "content": "What about it?"},
            {"role": "assistant", "content": "Which page?"},
        ],
    ]
    assert [turn["passed"] for turn in record["turns"]] == [None, True, True]
    assert [turn["tokens"] for turn in record["turns"]] == [120, 120, 120]
    assert record["turns"][0]["cost"] == pytest.approx(0.000072)


def test_dev_resume_refuses_different_prompt_and_reuses_completed_cases(monkeypatch, tmp_path):
    cases, lock = dev.load_cases("tune")
    monkeypatch.setattr(dev, "load_cases", lambda split: (cases[-1:], lock))
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    calls = []

    def fake_chat(self, messages, *, max_tokens=None, span_name="llm"):
        assert span_name == "llm.router"
        calls.append(messages[0]["content"])
        return json.dumps(
            {"intent": "out_of_scope", "standalone_query": "What's the best pizza place in Rome?"}
        )

    monkeypatch.setattr("nimbus_api.llm.ChatLLM.chat", fake_chat)
    args = ["--out", str(tmp_path), "--split", "tune", "--prompt"]
    dev.main([*args, "v2"])
    dev.main([*args, "v2", "--resume"])
    with pytest.raises(SystemExit):
        dev.main([*args, "v1", "--resume"])
    assert len(calls) == 1
    prompt = Path(__file__).resolve().parents[1] / "apps/api/src/nimbus_api/prompts/router.v2.md"
    assert calls[0].endswith(prompt.read_text())
    for name in ("summary.json", "results.jsonl"):
        saved = json.loads((tmp_path / name).read_text())
        assert saved["prompt_version"] == "v2"
        assert saved["prompt_sha256"] == sha256(prompt.read_bytes()).hexdigest()
