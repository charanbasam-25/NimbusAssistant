"""Router evaluation keeps expert source types separate from manual intent labels."""

import pytest
from build_wix_router_labels import derived_rows
from run_retrieval_v2 import Case
from run_wix_router import summarize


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
