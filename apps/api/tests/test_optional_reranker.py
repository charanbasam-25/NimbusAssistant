import pytest

from nimbus_api import reranker
from nimbus_api.config import load_tenant_config
from nimbus_api.dense import DenseUnavailable


def test_none_preserves_order_and_skips_loading(monkeypatch):
    settings = load_tenant_config("wix").retrieval
    assert settings.rerank == load_tenant_config("nimbus-cloud").retrieval.rerank == "none"
    hits = [{"source_path": "a"}, {"source_path": "b"}]
    monkeypatch.setattr(
        reranker, "score_passages", lambda *args: pytest.fail("Unexpected inference")
    )
    assert reranker.rerank_articles("query", hits, settings) is hits


def test_reorders_only_first_passage_per_article(monkeypatch):
    settings = load_tenant_config("wix").retrieval.model_copy(
        update={"rerank": "minilm", "rerank_depth": 2}
    )
    hits = [{"source_path": path, "chunk_id": i} for i, path in enumerate("aabc")]

    def scores(name, query, passages, cap):
        assert passages == [hits[0], hits[2]]
        assert cap == 256
        return [0, 1]

    monkeypatch.setattr(reranker, "score_passages", scores)
    ranked = reranker.rerank_articles("query", hits, settings)
    assert [hit["chunk_id"] for hit in ranked] == [2, 0, 1, 3]
    assert all(hit is hits[hit["chunk_id"]] for hit in ranked)


def test_invalid_scores_fail_closed(monkeypatch):
    settings = load_tenant_config("wix").retrieval.model_copy(update={"rerank": "minilm"})
    monkeypatch.setattr(reranker, "score_passages", lambda *args: [float("nan")])
    with pytest.raises(DenseUnavailable):
        reranker.rerank_articles("query", [{"source_path": "a"}], settings)


def test_token_cap_includes_heading_and_reserves_query_space():
    class Tokenizer:
        model_max_length = 512

        def encode(self, text, *, add_special_tokens):
            return text.split()

        def num_special_tokens_to_add(self, *, pair):
            return 3

        def __call__(self, texts, *, add_special_tokens, truncation, max_length):
            assert truncation and not add_special_tokens
            return {"input_ids": [text.split()[:max_length] for text in texts]}

        def prepare_for_model(self, query, *, pair_ids, return_attention_mask):
            return query, pair_ids

    hits = [{"heading": "two words", "content": "word " * 500}]
    for query, expected in [("short", 256), ("long " * 300, 209)]:
        [(question, passage)] = reranker.encode_pairs(Tokenizer(), query, hits, 256)
        assert question == query.split()
        assert len(passage) == expected
        assert passage[:2] == ["two", "words"]
