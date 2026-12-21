from nimbus_api import tickets


def test_wix_catalog_loads_and_validates():
    data, topics = tickets.catalog("wix")
    assert data["catalog_version"] == "topics-wix-v1"
    assert len(topics) == len(data["topics"])
    assert all(field.get("options") for topic in topics.values() for field in topic["fields"] if field["type"] == "select")
    assert topics["security_concern"]["notice"]
    assert topics["plans_billing"]["notice"]
