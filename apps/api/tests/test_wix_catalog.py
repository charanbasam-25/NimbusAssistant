import pytest
from nimbus_api import tickets


@pytest.mark.parametrize(
    "kind, hint", [("text", "x" * 161), ("text", 123), ("textarea", "Details")]
)
def test_invalid_field_hint(monkeypatch, kind, hint):
    data = {"base_fields": [{"type": kind, "hint": hint}], "topics": []}
    config = tickets.load_tenant_config("wix")
    monkeypatch.setattr(tickets, "load_tenant_config", lambda _: config)
    monkeypatch.setattr(tickets.yaml, "safe_load", lambda _: data)
    with pytest.raises(tickets.TenantConfigError, match="hint"):
        tickets.catalog.__wrapped__("wix")


def test_wix_catalog_loads_and_validates():
    data, topics = tickets.catalog("wix")
    assert data["catalog_version"] == "topics-wix-v1"
    assert len(topics) == len(data["topics"])
    assert all(
        field.get("options")
        for topic in topics.values()
        for field in topic["fields"]
        if field["type"] == "select"
    )
    assert topics["security_concern"]["notice"]
    assert topics["plans_billing"]["notice"]
