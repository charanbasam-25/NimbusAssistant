import pytest
from compare_wix_article_ranking import (
    case_row,
    diversified_top_k,
    rank_articles,
    summarize,
)
from run_retrieval_v2 import Case


def hit(article, chunk, score):
    return {"source_path": article, "chunk_id": chunk, "score": score}


def test_top_two_can_promote_a_multi_passage_article_but_caps_duplicate_bonus():
    hits = [
        hit("first", "a", 0.9),
        hit("multi", "b", 0.6),
        hit("multi", "c", 0.5),
        hit("multi", "d", 0.4),
    ]
    assert [row.id for row in rank_articles(hits)] == ["first", "multi"]
    aggregated = rank_articles(hits, aggregate=True)
    assert [row.id for row in aggregated] == ["multi", "first"]
    assert aggregated[0].score == pytest.approx(1.1)
    assert aggregated[0].representative == "b"


def test_equal_scores_keep_first_occurrence_order():
    hits = [hit("z", "a", 0.5), hit("a", "b", 0.5)]
    assert [row.id for row in rank_articles(hits, aggregate=True)] == ["z", "a"]
    vectors = {"a": [1, 0], "b": [0, 1]}
    assert [row.id for row in diversified_top_k(rank_articles(hits), vectors)] == [
        "z",
        "a",
    ]


def test_mmr_prefers_a_distinct_article_over_near_duplicate_with_similar_relevance():
    hits = [
        hit("first", "a", 0.9),
        hit("close", "b", 0.89),
        hit("different", "c", 0.88),
        hit("first", "d", 0.6),
    ]
    vectors = {"a": [1, 0], "b": [1, 0], "c": [0, 1]}
    selected = diversified_top_k(rank_articles(hits), vectors, k=2)
    assert [article.id for article in selected] == ["first", "different"]
    assert diversified_top_k([], {}) == []


def test_recall_reports_single_and_multi_gold_separately():
    single = Case("single", "fixture", ("a",), True)
    multi = Case("multi", "fixture", ("b", "c"), True)
    rows = [
        case_row(single, "first-hit", ["a"], 10),
        case_row(multi, "first-hit", ["b"], 20),
    ]
    result = summarize(rows)
    assert result["recall_at_5"] == 0.75
    assert result["single_gold"] == {"questions": 1, "recall_at_5": 1.0}
    assert result["multi_gold"] == {"questions": 1, "recall_at_5": 0.5}
    assert summarize(rows[:1])["multi_gold"] == {"questions": 0, "recall_at_5": None}
