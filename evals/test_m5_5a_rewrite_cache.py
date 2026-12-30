from m5_5a_rewrite_cache import MODEL, RewriteCache
from nimbus_api.llm import ChatLLM


def test_cached_replay_skips_hosted_calls(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTER_MODEL", MODEL)
    path = tmp_path / "cache.jsonl"
    calls = []

    def chat(self, messages, *, max_tokens):
        calls.append(messages)
        return "search terms"

    monkeypatch.setattr(ChatLLM, "chat", chat)
    first = RewriteCache(path).get("question", "rewrite")
    assert RewriteCache(path).get("question", "rewrite") == first
    assert len(calls) == 1
    assert RewriteCache(path).get("question", "hyde")["key"] != first["key"]
    assert len(calls) == 2
