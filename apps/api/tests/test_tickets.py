from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from nimbus_api import main, tickets
from nimbus_api.auth import TokenSettings, generate_keypair, issue_token
from nimbus_api.config import database_url
from nimbus_api.rate_limit import get_rate_store


def test_catalog_uses_existing_six_topics_and_shared_fields():
    data, topics = tickets.catalog()
    assert len(data["topics"]) == len(topics) == 6
    assert data["locked_fields"] == ["region", "email"]
    assert {field["name"] for field in tickets.editable_fields(topics["billing_refund"])} == {
        "subject",
        "description",
        "invoice_number",
        "reason",
    }


@pytest.mark.parametrize(
    "fields",
    [
        {"subject": "Card 4111 1111 1111 1111"},
        {"description": "Here is sk-test_not_a_real_key_123456"},
        {"invoice_number": "-----BEGIN RSA PRIVATE KEY-----"},
    ],
)
def test_rejects_sensitive_fields_before_draft_write(fields):
    class NoWrites:
        def set(self, *args, **kwargs):
            pytest.fail("Sensitive text reached Redis")

    owner = tickets.TicketOwner(uuid4(), "R1", "test@example.com")
    draft = tickets.DraftInput(topic_id="billing_refund", fields=fields)
    with pytest.raises(main.HTTPException) as raised:
        tickets.create_draft(NoWrites(), owner, draft)
    assert raised.value.status_code == 422
    assert raised.value.detail == "Please don't include card numbers or keys."


def test_guest_cannot_reach_ticket_storage(monkeypatch):
    def no_db():
        pytest.fail("Guest request reached the database")

    monkeypatch.setitem(main.app.dependency_overrides, main.get_db_connection, no_db)
    response = TestClient(main.app).post("/tickets/drafts", json={"topic_id": "other"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Please log in to open a ticket"


@pytest.mark.integration
def test_ticket_flow_uses_signed_owner_and_region_and_only_submits_on_confirmation(monkeypatch):
    private, public = generate_keypair()
    settings = TokenSettings(public_key_pem=public, private_key_pem=private)
    monkeypatch.setattr(main, "get_token_settings", lambda: settings)
    owners = [
        tickets.TicketOwner(id_, region, f"{id_}@example.com")
        for id_, region in [(uuid4(), "R1"), (uuid4(), "R1"), (uuid4(), "R2")]
    ]
    owner, peer, regional_peer = owners
    store = get_rate_store()
    cleanup = []
    client = TestClient(main.app)

    def auth(user, region=None):
        token = issue_token(settings, user.user_id, "user", region or user.region)
        return {"Authorization": f"Bearer {token}"}

    def create(user, fields):
        response = client.post(
            "/tickets/drafts",
            headers=auth(user),
            json={"topic_id": "billing_refund", "fields": fields},
        )
        assert response.status_code == 201
        draft = response.json()
        cleanup.append(tickets.draft_key(user, draft["id"]))
        return draft

    def confirm(draft, user, flag=True, region=None):
        return client.post(
            f"/tickets/{draft['id']}/confirm",
            headers=auth(user, region),
            json={"revision": draft["revision"], "confirm": flag},
        )

    def listed(user):
        return client.get("/tickets", headers=auth(user)).json()["tickets"]

    with psycopg.connect(database_url(), autocommit=True) as db:
        try:
            for user in owners:
                db.execute(
                    "INSERT INTO users (id,email,password_hash,home_region) VALUES (%s,%s,'fixture',%s)",
                    (user.user_id, user.email, user.region),
                )
            form = client.get("/tickets/topics/billing_refund", headers=auth(owner))
            assert form.headers["cache-control"] == "no-store"
            assert form.json()["locked"] == {"region": "R1", "email": owner.email}
            assert client.get("/tickets/topics/missing", headers=auth(owner)).status_code == 404
            assert (
                client.post(
                    "/tickets/drafts",
                    headers=auth(owner),
                    json={"topic_id": "billing_refund", "fields": {"region": "R2"}},
                ).status_code
                == 422
            )
            draft = create(owner, {"subject": "Refund"})
            assert draft["missing_fields"] == ["description", "invoice_number"]
            path = "/tickets/drafts/" + draft["id"]
            assert client.get(path, headers=auth(peer)).status_code == 404
            assert client.get(path, headers=auth(regional_peer)).status_code == 404
            assert client.get(path, headers=auth(owner, "R2")).status_code == 401
            assert confirm(draft, owner).status_code == 422
            assert listed(owner) == []

            fields = {
                "subject": "Refund",
                "description": "Duplicate charge.",
                "invoice_number": "INV-42",
            }
            edit = client.patch(
                path,
                headers=auth(owner),
                json={
                    "revision": draft["revision"],
                    "fields": {**fields, "reason": "undefined"},
                },
            )
            assert edit.status_code == 422
            assert (
                client.patch(
                    path,
                    headers=auth(peer),
                    json={
                        "revision": draft["revision"],
                        "fields": fields,
                    },
                ).status_code
                == 404
            )
            review = client.patch(
                path,
                headers=auth(owner),
                json={
                    "revision": draft["revision"],
                    "fields": fields,
                },
            ).json()
            assert review["revision"] != draft["revision"]
            assert confirm(draft, owner).status_code == 409
            assert confirm(review, peer).status_code == 404
            assert confirm(review, regional_peer).status_code == 404
            assert confirm(review, owner, region="R2").status_code == 401
            for flag in (False, 1, "true"):
                assert confirm(review, owner, flag).status_code == 422
            assert listed(owner) == []

            result = confirm(review, owner)
            assert result.status_code == 200, result.text
            ticket = result.json()
            assert ticket["status"] == "submitted"
            assert ticket["queue"] == "billing-R1"
            assert ticket["fields"] == {"invoice_number": "INV-42"}
            assert confirm(review, owner).json()["id"] == ticket["id"]
            assert client.get(path, headers=auth(owner)).status_code == 404
            assert len(listed(owner)) == 1
            assert listed(peer) == []
            r2_draft = create(regional_peer, fields)
            assert confirm(r2_draft, regional_peer).json()["queue"] == "billing-R2"
        finally:
            ids = [user.user_id for user in owners]
            db.execute("DELETE FROM tickets WHERE owner_user_id = ANY(%s)", (ids,))
            db.execute("DELETE FROM users WHERE id = ANY(%s)", (ids,))
            if cleanup:
                store.delete(*cleanup)
