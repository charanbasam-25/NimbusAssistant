from types import SimpleNamespace

import pytest

from nimbus_api import hybrid, main
from nimbus_api.config import RetrievalWeights, load_tenant_config


def hit(chunk):
    return {"chunk_id": chunk, "source_path": f"{chunk}.md", "score": 100}


def test_weighted_rrf_uses_ranks_and_combines_the_same_passage():
    dense = [hit("d"), hit("shared")]
    bm25 = [hit("b"), hit("shared")]
    weights = RetrievalWeights(dense=0.2, bm25=0.8)
    ranked = hybrid.weighted_rrf(dense, bm25, weights)
    assert [item["chunk_id"] for item in ranked] == ["shared", "b", "d"]
    assert [item["score"] for item in ranked] == pytest.approx([1 / 62, 0.8 / 61, 0.2 / 61])
    assert dense[0]["score"] == bm25[0]["score"] == 100


def test_ties_are_stable_and_duplicate_passages_only_count_once():
    weights = RetrievalWeights(dense=0.5, bm25=0.5)
    results = hybrid.weighted_rrf([hit("z"), hit("z")], [hit("a")], weights)
    assert [item["chunk_id"] for item in results] == ["a", "z"]
    assert [item["score"] for item in results] == pytest.approx([0.5 / 61] * 2)
    assert hybrid.weighted_rrf([], [], weights) == []


def test_fusion_forwards_scope_and_candidate_budget(monkeypatch):
    calls = []

    def dense(db, query, persona, tenant, *, limit):
        calls.append((db, query, persona, tenant, "dense", limit))
        return [hit("d")]

    def bm25(db, query, persona, limit, *, tenant_id):
        calls.append((db, query, persona, tenant_id, limit))
        return [hit("b")]

    monkeypatch.setattr(hybrid, "dense_candidates", dense)
    monkeypatch.setattr(hybrid, "search_bm25", bm25)
    db = object()
    weights = RetrievalWeights(dense=0.7, bm25=0.3)
    assert [
        item["chunk_id"]
        for item in hybrid.hybrid_candidates(db, "topic", "R2", "wix", weights, depth=40)
    ] == [
        "d",
        "b",
    ]
    assert calls == [(db, "topic", "R2", "wix", "dense", 40), (db, "topic", "R2", "wix", 40)]


def test_zero_dense_weight_does_not_call_embedding_service(monkeypatch):
    def unavailable(*args):
        pytest.fail("dense search ran with zero dense weight")

    monkeypatch.setattr(hybrid, "dense_candidates", unavailable)
    monkeypatch.setattr(hybrid, "search_bm25", lambda *args, **kwargs: [hit("b")])
    weights = RetrievalWeights(dense=0.0, bm25=1.0)
    ranked = hybrid.hybrid_candidates(None, "topic", "guest", "nimbus-cloud", weights)
    assert ranked == [{**hit("b"), "score": 1 / 61}]


def test_answer_path_uses_configured_hybrid_weights_and_top_k(monkeypatch):
    config = load_tenant_config("wix")
    settings = config.retrieval.model_copy(update={"answer_mode": "hybrid", "top_k": 1})
    db = object()

    def candidates(connection, query, persona, tenant, weights, *, depth):
        assert depth == settings.hybrid_candidate_depth == 40
        assert (connection, query, persona, tenant, weights) == (
            db,
            "topic",
            "R1",
            "wix",
            settings.weights,
        )
        return [hit("a"), hit("b")]

    monkeypatch.setattr(main, "hybrid_candidates", candidates)
    assert main.answer_passages(db, "topic", "R1", "wix", SimpleNamespace(retrieval=settings)) == [
        hit("a")
    ]


def test_title_overlap_breaks_only_a_primary_score_tie():
    dense = [{**hit("a"), "title": "Overview"}, {**hit("z"), "title": "Booking Setup"}]
    lexical = [{**hit("z"), "title": "Booking Setup"}, {**hit("a"), "title": "Overview"}]
    equal = RetrievalWeights(dense=0.5, bm25=0.5)
    assert hybrid.rank_answer_articles("booking", dense, lexical, equal, mode="hybrid")[0] == [
        "a.md",
        "z.md",
    ]
    assert hybrid.rank_answer_articles("booking", dense, lexical, equal, mode="hybrid-title-tie")[
        0
    ] == ["z.md", "a.md"]
    stronger = RetrievalWeights(dense=0.8, bm25=0.2)
    assert hybrid.rank_answer_articles(
        "booking", dense, lexical, stronger, mode="hybrid-title-tie"
    )[0] == ["a.md", "z.md"]


@pytest.mark.parametrize(
    "mode", ["hybrid-article-score", "hybrid-title-tie", "hybrid-article-score-title-tie"]
)
def test_answer_modes_use_tenant_scoped_inputs(monkeypatch, mode):
    config = load_tenant_config("wix")
    settings = type(config.retrieval).model_validate(
        dict(config.retrieval.model_dump(), answer_mode=mode, top_k=1)
    )
    db = object()

    def inputs(connection, query, persona, tenant_id, weights, *, depth, prefer_postings):
        assert prefer_postings
        assert (connection, query, persona, tenant_id, weights, depth) == (
            db,
            "booking",
            "R2",
            "wix",
            settings.weights,
            settings.hybrid_candidate_depth,
        )
        return [hit("winner")], []

    monkeypatch.setattr(main, "hybrid_inputs", inputs)
    result = main.answer_passages(
        db, "booking", "R2", "wix", config.model_copy(update={"retrieval": settings})
    )
    assert [row["chunk_id"] for row in result] == ["winner"]
