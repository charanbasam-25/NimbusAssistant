from compare_wix_article_fusion import (
    ARMS,
    article_rrf,
    needs_bm25,
    paired_interval,
    rank,
)


def hit(article, chunk, score=0.7):
    return {"source_path": article, "chunk_id": chunk, "score": score}


def test_article_fusion_combines_different_chunks_with_one_vote_per_ranker():
    dense = [hit("dense-only", "d"), hit("both", "b1"), hit("both", "b2")]
    lexical = [hit("lexical-only", "l"), hit("both", "b3")]
    assert article_rrf(dense, lexical, rank_constant=60, dense_weight=0.5) == [
        "both",
        "dense-only",
        "lexical-only",
    ]
    assert rank(ARMS["chunk-40"], dense, lexical)[0] == "dense-only"


def test_conditional_dense_margin_uses_distinct_articles():
    arm = ARMS["article-40-conditional"]
    dense = [hit("first", "x", 0.9), hit("first", "y", 0.89), hit("second", "z", 0.8)]
    assert not needs_bm25(arm, dense)
    assert rank(arm, dense, [hit("lexical", "l")]) == ["first", "second"]
    assert needs_bm25(arm, dense[:2])
    assert needs_bm25(arm, [hit("first", "x", 0.9), hit("second", "z", 0.89)])


def test_paired_interval_preserves_direction():
    before = [{"question_id": "a", "recall_at_5": 0.5}]
    after = [{"question_id": "a", "recall_at_5": 1.0}]
    assert paired_interval(after, before, samples=100) == {
        "delta": 0.5,
        "ci95": [0.5, 0.5],
        "improved": 1,
        "worsened": 0,
    }


def test_normalized_scores_keep_a_large_dense_gap():
    from compare_wix_article_fusion import article_score_fusion

    dense = [hit("strong", "a", 0.95), hit("shared", "b", 0.51), hit("other", "c", 0.5)]
    lexical = [hit("shared", "d", 5), hit("other", "e", 2)]
    assert article_score_fusion(dense, lexical, dense_weight=0.75) == [
        "strong",
        "shared",
        "other",
    ]
