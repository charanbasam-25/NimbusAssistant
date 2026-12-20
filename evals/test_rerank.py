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


def test_length_sort_restores_passage_order(monkeypatch):
    import sys
    from types import SimpleNamespace

    from rerank import PassageReranker

    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace())
    scorer = PassageReranker.__new__(PassageReranker)
    scorer.longest_pair = 0
    scorer.max_length = 100
    scorer.sort_by_length = True
    scorer.encoder = SimpleNamespace(
        tokenizer=lambda queries, texts, **kwargs: {
            "length": [len(text) for text in texts]
        },
    )
    objects = [("", "long"), ("", "a"), ("", "middle")]
    seen = []

    def predict(pairs):
        seen.extend(text for _, text in pairs)
        return [len(text) for _, text in pairs]

    scorer.predict = predict
    hits = [{"heading": heading, "content": text} for heading, text in objects]
    assert scorer.score("query", hits) == [4, 1, 6]
    assert seen == ["a", "long", "middle"]


def test_overflow_windows_use_configured_batch_size(monkeypatch):
    import sys
    from contextlib import nullcontext
    from types import SimpleNamespace

    from rerank import PassageReranker

    monkeypatch.setitem(
        sys.modules, "torch", SimpleNamespace(inference_mode=nullcontext)
    )

    class Tokenizer:
        def __call__(self, queries, texts, *, truncation, **kwargs):
            if not truncation:
                return {"length": [30, 6, 10]}
            return {
                "input_ids": [[7], [9], [1], [3], [4]],
                "overflow_to_sample_mapping": [0, 0, 0, 1, 2],
            }

        def pad(self, batch, **kwargs):
            return SimpleNamespace(
                to=lambda device: {"input_ids": [row["input_ids"][0] for row in batch]}
            )

    def model(*, input_ids):
        return SimpleNamespace(
            logits=SimpleNamespace(
                flatten=lambda: SimpleNamespace(tolist=lambda: input_ids)
            )
        )

    scorer = PassageReranker.__new__(PassageReranker)
    scorer.longest_pair = scorer.windowed = 0
    scorer.max_length = 12
    scorer.batch_size = 4
    scorer.device = "cpu"
    scorer.encoder = SimpleNamespace(tokenizer=Tokenizer(), model=model)
    hits = [{"heading": "", "content": str(i), "chunk_id": str(i)} for i in range(3)]
    assert scorer.score("query", hits) == [9, 3, 4]
    assert scorer.windowed == 1
