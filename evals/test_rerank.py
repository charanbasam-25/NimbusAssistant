import pytest
import run_retrieval
from rerank import rerank


class FakeReranker:
    def __init__(self, scores):
        self.scores = scores
        self.seen = []

    def score(self, query, hits):
        self.seen.extend(h["chunk_id"] for h in hits)
        return self.scores


def test_order_and_stable_ties():
    hits = [{"chunk_id": s} for s in "abc"]
    ranked = rerank("query", hits, FakeReranker([0, 1, 1]))
    assert [h["chunk_id"] for h in ranked] == list("bca")
    assert all("rerank_score" not in h for h in hits)


def test_empty_candidates_skip_inference():
    assert rerank("query", [], None) == []


@pytest.mark.parametrize("mode", ["vector", "hybrid"])
def test_persona_scoped_search_precedes_reranking(monkeypatch, mode):
    docs = [
        {"chunk_id": "public", "audience": "public"},
        {"chunk_id": "internal", "audience": "internal"},
    ]
    calls = []

    def scoped(connection, question, limit, option):
        assert question["persona"] == "guest"
        calls.append(option)
        return [d for d in docs if d["audience"] == "public"]

    monkeypatch.setattr(run_retrieval, "search_vector", scoped)
    monkeypatch.setattr(run_retrieval, "retrieve_keyword_baseline", scoped)
    scorer = FakeReranker([1])
    run_retrieval.rank_candidates(
        None, {"query": "fees", "persona": "guest"}, 20, mode, "spec", scorer
    )
    assert calls == (["spec", "bm25"] if mode == "hybrid" else ["spec"])
    assert scorer.seen == ["public"]
