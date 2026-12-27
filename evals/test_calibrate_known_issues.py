import pytest

from calibrate_known_issues import ScoredQuestion, calibrate, metrics


def scored(gold, *scores):
    hits = [
        {"source_path": id_, "title": id_, "score": score}
        for id_, score in scores
    ]
    return ScoredQuestion("question", (gold,) if gold else (), hits)


def test_metrics_count_articles_for_precision_and_questions_for_recall_and_fpr():
    rows = [
        scored("a", ("wrong", 0.9), ("a", 0.7)),
        scored("b", ("wrong", 0.8), ("b", 0.6)),
        scored(None, ("a", 0.8), ("b", 0.7)),
        scored(None, ("a", 0.6)),
    ]
    result = metrics(rows, 0.7)
    assert result["precision"] == pytest.approx(1 / 5)
    assert result["recall"] == 0.5
    assert result["false_positive_rate"] == 0.5


def test_selects_lowest_qualifying_dev_threshold_and_scores_test_once():
    dev = [scored("a", ("a", 0.8))] * 9 + [scored(None, ("b", 0.55), ("c", 0.54))]
    test = [scored("a", ("a", 0.54)), scored(None, ("b", 0.9))]
    result = calibrate(dev, test)
    assert len(result["dev"]) == 61
    assert result["dev"][0]["threshold"] == 0.30
    assert result["dev"][-1]["threshold"] == 0.90
    assert result["selected_threshold"] == 0.55
    assert result["test"]["precision"] == result["test"]["recall"] == 0
    assert [row["title"] for row in result["highest_scoring_negatives"]] == ["b", "b"]


def test_empty_predictions_do_not_qualify():
    result = calibrate([scored("a", ("wrong", 0.4))], [])
    assert result["selected_threshold"] is None
    assert result["test"] is None
