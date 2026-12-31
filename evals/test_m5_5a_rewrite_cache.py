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


def test_legacy_and_capped_keys(tmp_path, monkeypatch):
    import json

    from m5_5a_rewrite_cache import NANO, digest, prompt

    def chat(self, messages, *, max_tokens):
        self.finish_reason = "length"
        return "text"

    monkeypatch.setattr(ChatLLM, "chat", chat)
    path = tmp_path / "cache.jsonl"
    rows = [
        RewriteCache(path, model=model, max_tokens=cap).get("question", "hyde")
        for model in (MODEL, NANO, "gpt-5.4-mini-2026-03-17", "gpt-5.4-2026-03-05")
        for cap in (96, 48)
    ]
    legacy = ["hyde.v1.md", digest(prompt("hyde")), MODEL, "question"]
    assert rows[0]["key"] == digest(json.dumps(legacy))
    assert len({row["key"] for row in rows}) == 8
    assert all(row["finish_reason"] == "length" for row in rows)


def test_v3_wrong_sha_rejected(tmp_path):
    import json

    import pytest
    from verify_wix_holdout_v2 import load_locked

    path = tmp_path / "wix-holdout-v3.jsonl"
    path.write_text("{}\n")
    path.with_suffix(".lock.json").write_text(
        json.dumps(
            {"sha256": "0" * 64, "dataset_revision": "revision", "answerable": 28}
        )
    )
    with pytest.raises(ValueError, match="Holdout lock"):
        load_locked({"revision": "revision"}, path)
