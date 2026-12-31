import pytest

from nimbus_api import hybrid, query_rewrite
from nimbus_api.config import load_tenant_config
from nimbus_api.llm import ChatServiceError


def test_none_preserves_original_and_skips_chat(monkeypatch):
    settings = load_tenant_config("wix").retrieval
    assert (
        settings.query_rewrite
        == load_tenant_config("nimbus-cloud").retrieval.query_rewrite
        == "none"
    )
    monkeypatch.setattr(query_rewrite, "router_model", lambda: pytest.fail("Unexpected chat"))
    query = "Original query"
    assert query_rewrite.rewrite_query(query, settings.query_rewrite) == query


def test_masks_before_sending_and_after_receiving():
    class Chat:
        def chat(self, messages, *, max_tokens):
            assert "user@fixture.test" not in messages[-1]["content"]
            return "Contact other@fixture.test"

    result = query_rewrite.rewrite_query(
        "Contact user@fixture.test",
        "rewrite",
        generator=lambda query, kind: query_rewrite.generate(Chat(), query, kind),
    )
    assert "other@fixture.test" not in result


@pytest.mark.parametrize("value", ["", "  ", "two\nlines", ChatServiceError("unavailable")])
def test_failed_rewrite_uses_original_once(monkeypatch, value):
    settings = load_tenant_config("wix").retrieval.model_copy(update={"query_rewrite": "fuse"})
    calls = []

    def generate(*args):
        if isinstance(value, Exception):
            raise value
        return value

    def inputs(db, query, persona, tenant, weights, **options):
        calls.append(query)
        return [], []

    monkeypatch.setattr(hybrid, "hybrid_inputs", inputs)
    hybrid.rewritten_articles(None, "original", "R1", "wix", settings, 40, generator=generate)
    assert calls == ["original"]


@pytest.mark.parametrize(
    ("mode", "dense", "lexical"),
    [
        ("rewrite", ["new"], ["new"]),
        ("fuse", ["old", "new"], ["old", "new"]),
        ("hyde", ["new"], ["old"]),
    ],
)
def test_query_changes_only_text(monkeypatch, mode, dense, lexical):
    settings = load_tenant_config("wix").retrieval.model_copy(update={"query_rewrite": mode})
    db = object()
    calls = {"dense": [], "lexical": []}

    def retrieve(connection, query, persona, tenant_id, *, limit):
        assert (connection, persona, tenant_id, limit) == (db, "R2", "wix", 40)
        calls["dense"].append(query)
        return [{"source_path": query, "chunk_id": query, "score": 1}]

    def bm25(connection, query, persona, limit, *, tenant_id, prefer_postings):
        assert (connection, persona, tenant_id, limit, prefer_postings) == (
            db,
            "R2",
            "wix",
            40,
            True,
        )
        calls["lexical"].append(query)
        return []

    monkeypatch.setattr(hybrid, "dense_candidates", retrieve)
    monkeypatch.setattr(hybrid, "search_bm25", bm25)
    order, hits = hybrid.rewritten_articles(
        db, "old", "R2", "wix", settings, 40, generator=lambda *_: "new"
    )
    assert calls == {"dense": dense, "lexical": lexical}
    assert set(order) == set(dense) == {h["source_path"] for h in hits}


def test_hyde_settings_reach_chat(monkeypatch):
    from nimbus_api.llm import ChatLLM

    settings = load_tenant_config("wix").retrieval
    assert settings.hyde_model is None and settings.hyde_max_tokens == 96
    monkeypatch.setenv("ROUTER_MODEL", "router")
    calls = []

    def chat(self, messages, *, max_tokens):
        calls.append((self.model, max_tokens))
        return "passage"

    monkeypatch.setattr(ChatLLM, "chat", chat)
    monkeypatch.setattr(hybrid, "hybrid_inputs", lambda *args, **kwargs: ([], []))
    custom = settings.model_copy(update={"hyde_model": "nano", "hyde_max_tokens": 17})
    for config, mode in [(settings, "hyde"), (custom, "hyde"), (custom, "rewrite")]:
        hybrid.rewritten_articles(
            None, "question", "guest", "wix", config.model_copy(update={"query_rewrite": mode}), 40
        )
    assert calls == [("router", 96), ("nano", 17), ("router", 48)]
    with pytest.raises(ValueError):
        type(settings).model_validate({**settings.model_dump(), "hyde_max_tokens": 0})
