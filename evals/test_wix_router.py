"""Router evaluation keeps expert source types separate from manual intent labels."""

import json
from hashlib import sha256
from pathlib import Path

import pytest
import run_wix_router
from build_wix_router_labels import derived_rows
from run_retrieval_v2 import Case
from run_wix_router import summarize


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_manual_replay_prompt_metadata_and_hosted_opt_in(monkeypatch, tmp_path, version):
    calls = []

    def fake_chat(self, messages, *, max_tokens=None):
        calls.append(messages[0]["content"])
        return json.dumps({"intent": "how_to", "standalone_query": "How do I publish?"})

    monkeypatch.setattr(run_wix_router.ChatLLM, "chat", fake_chat)
    args = [
        "--cohort",
        "manual",
        "--limit",
        "1",
        "--model-id",
        "fake",
        "--base-url",
        "https://router.example.test/v1?key=private",
        "--output-dir",
        str(tmp_path),
    ]
    if version == "v2":
        args += ["--router-prompt", "v2"]
    with pytest.raises(SystemExit):
        run_wix_router.main(args)
    assert not calls
    run_wix_router.main([*args, "--allow-hosted"])
    prompt = (
        Path(__file__).resolve().parents[1] / f"apps/api/src/nimbus_api/prompts/router.{version}.md"
    )
    assert len(calls) == 1 and calls[0].endswith(prompt.read_text())
    for name in ("summary.json", "run.json", "cases.jsonl"):
        saved = json.loads((tmp_path / name).read_text())
        assert saved["prompt_version"] == version
        assert saved["prompt_sha256"] == sha256(prompt.read_bytes()).hexdigest()
        assert "private" not in str(saved)
    metadata = json.loads((tmp_path / "run.json").read_text())
    assert metadata["base_url_host"] == "router.example.test"
    assert metadata["allow_hosted"] is True


def test_expert_proxy_preserves_question_and_all_gold_types():
    cases = [Case("expert:1", "How does this work?", ("article-1", "request-2"), True)]
    with pytest.raises(ValueError, match="200 distinct"):
        derived_rows(cases, {"article-1": "article", "request-2": "feature_request"})
    cases = [
        Case(f"expert:{i}", "How does this work?", ("article-1", "request-2"), True)
        for i in range(1, 201)
    ]
    rows = derived_rows(cases, {"article-1": "article", "request-2": "feature_request"})
    assert rows[0]["id"] == "expert:1"
    assert rows[0]["gold_article_ids"] == ["article-1", "request-2"]
    assert rows[0]["source_article_types"] == ["article", "feature_request"]
    assert rows[0]["compatible_intents"] == [
        "feature_request",
        "how_to",
        "troubleshoot",
    ]
    assert rows[0]["provenance"].endswith("weak-intent-proxy")


def test_invalid_predictions_count_as_failures_and_manual_metrics_stay_separate():
    rows = [
        {
            "cohort": "expert",
            "predicted_intent": "how_to",
            "aligned": True,
            "latency_ms": 10,
        },
        {
            "cohort": "manual",
            "predicted_intent": None,
            "gold_intent": "ticket_status",
            "aligned": False,
            "clarification_correct": False,
            "latency_ms": 20,
        },
    ]
    result = summarize(rows)
    assert result["expert"]["alignment"] == 1
    assert result["manual"]["alignment"] == 0
    assert result["manual"]["invalid"] == 1
    assert result["manual"]["by_intent"]["ticket_status"] == {"total": 1, "correct": 0}
