from types import SimpleNamespace

import pytest
from compare_wix_reranking import case_metrics, evaluate_case, promotion
from run_retrieval_v2 import Case


@pytest.mark.parametrize(
    ("recall", "p95", "enable"),
    [
        (0.63, 499.9, True),
        (0.629, 400, False),
        (0.70, 500, False),
        (0.70, 501, False),
    ],
)
def test_gate_requires_three_points_and_strictly_less_than_500_ms(recall, p95, enable):
    decision = promotion({"recall_at_5": 0.60}, {"recall_at_5": recall, "p95_ms": p95})
    assert decision["enable"] is enable


def test_metrics_use_distinct_articles_and_first_gold_rank():
    hits = [{"source_path": id_} for id_ in ("a", "a", "gold", "b")]
    assert case_metrics(hits, ("gold", "other")) == {
        "ranked_ids": ["a", "gold", "b"],
        "recall_at_5": 0.5,
        "mrr_at_20": 0.5,
    }


def test_scope_is_checked_before_any_reranking(monkeypatch):
    import compare_wix_reranking as experiment

    case = Case("fixture", "question", ("wix-source",), True)
    settings = SimpleNamespace(hybrid_candidate_depth=40, weights=None)
    monkeypatch.setattr(experiment, "embed", lambda _: [[1.0]])
    monkeypatch.setattr(experiment, "sql_search", lambda *args: ([], 0))
    monkeypatch.setattr(experiment, "search_bm25", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        experiment, "weighted_rrf", lambda *args: [{"source_path": "other-tenant"}]
    )
    monkeypatch.setattr(
        experiment, "rerank", lambda *args: pytest.fail("reranker received a leak")
    )
    with pytest.raises(ValueError, match="outside Wix public scope"):
        evaluate_case(None, case, settings, {}, object(), {"wix-source"})
