from uuid import uuid4

import pytest
import yaml
from fastapi.testclient import TestClient
from nimbus_api import main, tickets
from nimbus_api.auth import TokenSettings, generate_keypair, issue_token
from nimbus_api.config import TenantConfigError, load_tenant_config
from nimbus_api.llm import ChatLLM, FakeLLM


def write_config(root, content):
    path = root / "config/tenants/fixture.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump(content), encoding="utf-8")


def test_repo_configs_preserve_nimbus_defaults_and_gate_wix_tickets():
    nimbus = load_tenant_config("nimbus-cloud")
    wix = load_tenant_config("wix")
    assert nimbus.answer_flow == "direct"
    assert nimbus.suggestions == (
        "How do I update an item in a React state array?",
        "How do I update an object in React state?",
    )
    assert wix.answer_flow == "agentic"
    assert (nimbus.retrieval.search_mode, nimbus.retrieval.answer_mode, nimbus.retrieval.top_k) == (
        "keyword",
        "dense",
        5,
    )
    assert nimbus.prompts.answer == "grounded-regional"
    assert nimbus.prompts.router == "v1"
    assert wix.prompts.router == "v2"
    assert (nimbus.retrieval.answer_max_tokens, nimbus.retrieval.answer_selection) == (
        512,
        "5+siblings",
    )
    assert (wix.retrieval.answer_max_tokens, wix.retrieval.answer_selection) == (768, "5+siblings")
    assert tickets.catalog()[0]["catalog_version"] == "topics-v1"
    assert "submit_ticket" in nimbus.enabled_tools
    assert wix.prompts.answer == "grounded-public"
    assert (wix.retrieval.answer_mode, wix.retrieval.hybrid_candidate_depth) == (
        "hybrid-article-score",
        40,
    )
    assert wix.ticket_catalog == "data/tickets/topics-wix.yaml"
    assert wix.enabled_tools == ("retrieve", "ticket_catalog", "draft_ticket", "submit_ticket")


def test_invalid_guest_tenant_fails_at_startup(monkeypatch):
    monkeypatch.setenv("NIMBUS_GUEST_TENANT", "../wix")
    with pytest.raises(ValueError, match="NIMBUS_GUEST_TENANT"):
        main.validate_guest_tenant()

    monkeypatch.setenv("NIMBUS_GUEST_TENANT", "missing-tenant")
    from nimbus_api.config import TenantConfigError

    with pytest.raises(TenantConfigError):
        main.validate_guest_tenant()


def test_tenant_suggestions_accept_three_prompts_at_length_limits(tmp_path):
    content = load_tenant_config("nimbus-cloud").model_dump(mode="json")
    content.update(ticket_catalog=None, ticket_rule_topics=None, enabled_tools=["retrieve"])
    content["suggestions"] = ["Ask", "Question", "x" * 120]
    write_config(tmp_path, content)
    assert load_tenant_config("fixture", tmp_path).suggestions == tuple(content["suggestions"])


@pytest.mark.parametrize("suggestions", [["Ask"] * 4, ["Hi"], ["   "], ["x" * 121], [123], "Ask"])
def test_invalid_tenant_suggestions(tmp_path, suggestions):
    content = load_tenant_config("nimbus-cloud").model_dump(mode="json")
    content.update(ticket_catalog=None, ticket_rule_topics=None, enabled_tools=["retrieve"])
    content["suggestions"] = suggestions
    write_config(tmp_path, content)
    with pytest.raises(TenantConfigError, match="fixture"):
        load_tenant_config("fixture", tmp_path)


@pytest.mark.parametrize("version", ["v2", "v3"])
def test_tenant_router_prompt_validation(tmp_path, version):
    content = load_tenant_config("nimbus-cloud").model_dump(mode="json")
    content.update(ticket_catalog=None, ticket_rule_topics=None, enabled_tools=["retrieve"])
    content["prompts"]["router"] = version
    write_config(tmp_path, content)
    if version == "v2":
        assert load_tenant_config("fixture", tmp_path).prompts.router == version
    else:
        with pytest.raises(TenantConfigError):
            load_tenant_config("fixture", tmp_path)


@pytest.mark.parametrize(
    "section, key, value",
    [
        ("retrieval", "top_k", 0),
        ("retrieval", "answer_max_tokens", 0),
        ("retrieval", "hybrid_candidate_depth", 41),
        ("retrieval", "answer_max_tokens", "768"),
        ("retrieval", "answer_selection", "unvalidated"),
        ("retrieval", "top_k", "5"),
        ("retrieval", "search_mode", "unavailable-mode"),
        ("retrieval", "weights", {"dense": 0.8, "bm25": 0.8}),
        ("retrieval", "weights", {"dense": float("nan"), "bm25": 0.5}),
        ("prompts", "answer", "missing-prompt"),
        (None, "enabled_tools", ["retrieve", "invented"]),
        (None, "enabled_tools", ["retrieve", "retrieve"]),
        (None, "enabled_tools", ["retrieve", "submit_ticket"]),
        (None, "ticket_catalog", "../topics.yaml"),
        (None, "ticket_catalog", "data/tickets/missing.yaml"),
        (None, "unknown_field", True),
    ],
)
def test_invalid_configs_fail_closed(tmp_path, section, key, value):
    content = load_tenant_config("wix").model_dump(mode="json")
    target = content[section] if section else content
    target[key] = value
    write_config(tmp_path, content)
    with pytest.raises(TenantConfigError):
        load_tenant_config("fixture", tmp_path)


@pytest.mark.parametrize("tenant_id", ["../wix", "missing"])
def test_no_fallback_for_unknown_tenant(tmp_path, tenant_id):
    with pytest.raises(TenantConfigError):
        load_tenant_config(tenant_id, tmp_path)


def test_signed_tenant_config_controls_search_answer_and_ticket_tools(monkeypatch):
    monkeypatch.setenv("NIMBUS_GUEST_TENANT", "nimbus-cloud")
    private, public = generate_keypair()
    keys = TokenSettings(private_key_pem=private, public_key_pem=public)
    monkeypatch.setattr(main, "get_token_settings", lambda: keys)
    db = object()
    monkeypatch.setitem(main.app.dependency_overrides, main.get_db_connection, lambda: db)
    monkeypatch.setitem(
        main.app.dependency_overrides, main.check_answer_budget, lambda: "signed_in"
    )
    monkeypatch.setitem(
        main.app.dependency_overrides, ChatLLM.from_env, lambda: FakeLLM("Example setup [1].")
    )
    monkeypatch.setitem(
        main.app.dependency_overrides,
        main.ticket_owner,
        lambda: tickets.TicketOwner(uuid4(), "R1", "fixture@example.test", "wix"),
    )
    config = load_tenant_config("wix").model_dump(mode="json")
    config["retrieval"].update(search_mode="dense", answer_mode="keyword", top_k=2)
    wix = main.TenantConfig.model_validate(config)
    cloud = load_tenant_config("nimbus-cloud")
    configs = {"wix": wix, "nimbus-cloud": cloud}

    def load(tenant_id):
        if tenant_id not in configs:
            raise TenantConfigError("fixture tenant missing")
        return configs[tenant_id]

    monkeypatch.setattr(main, "load_tenant_config", load)
    hit = {
        "chunk_id": "1",
        "score": 1.0,
        "source_path": "wix.md",
        "source_url": "synthetic://wix",
        "heading": "Setup",
        "content": "Example setup.",
    }
    calls = []

    def keyword(connection, query, persona, limit, *, tenant_id):
        calls.append(("keyword", limit, tenant_id))
        return [hit]

    def dense(connection, query, persona, limit, *, tenant_id):
        calls.append(("dense", limit, tenant_id))
        return [hit]

    monkeypatch.setattr(main, "search_chunks", keyword)
    monkeypatch.setattr(main, "search_dense_pages", dense)

    def headers(tenant):
        token = issue_token(keys, uuid4(), "user", "R1", tenant_id=tenant)
        return {"Authorization": f"Bearer {token}"}

    query = {"query": "How does setup work?"}
    with TestClient(main.app) as client:
        assert client.post("/v1/retrieval/search", json=query).status_code == 200
        assert (
            client.post("/v1/retrieval/search", json=query, headers=headers("wix")).status_code
            == 200
        )
        override = {**query, "mode": "keyword", "limit": 1}
        assert (
            client.post("/v1/retrieval/search", json=override, headers=headers("wix")).status_code
            == 200
        )
        assert (
            client.post("/v1/retrieval/search", json=query, headers=headers("missing")).status_code
            == 503
        )
        assert client.post("/v1/retrieval/search", json={**query, "mode": None}).status_code == 422
        answer = client.post("/v1/answers", json=query, headers=headers("wix"))
        assert answer.status_code == 200
        assert answer.json()["prompt_version"] == "wix-grounded-v1"
        assert client.get("/tickets/topics").status_code == 200
        assert (
            client.post(
                "/tickets/assist", json={"message": "I need help with billing."}
            ).status_code
            == 403
        )

    assert calls == [
        ("keyword", 5, "nimbus-cloud"),
        ("dense", 2, "wix"),
        ("keyword", 1, "wix"),
        ("keyword", 20, "wix"),
    ]
