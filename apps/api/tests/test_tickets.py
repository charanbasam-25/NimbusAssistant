import json
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from nimbus_api import main, ticket_assist, tickets
from nimbus_api.auth import TokenSettings, generate_keypair, issue_token
from nimbus_api.config import database_url
from nimbus_api.llm import FakeLLM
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


@pytest.mark.parametrize(
    ("path", "payload"),
    [("/tickets/drafts", {"topic_id": "other"}), ("/tickets/assist", {"message": "Request help"})],
)
def test_guest_cannot_reach_ticket_storage(monkeypatch, path, payload):
    def no_db():
        pytest.fail("Guest request reached the database")

    monkeypatch.setitem(main.app.dependency_overrides, main.get_db_connection, no_db)
    response = TestClient(main.app).post(path, json=payload)
    assert response.status_code == 401
    assert response.json()["detail"] == "Please log in to open a ticket"


def test_wix_form_confirmation_rejects_before_storage(monkeypatch):
    owner = tickets.TicketOwner(uuid4(), "R1", "owner@example.test", "wix")
    monkeypatch.setitem(main.app.dependency_overrides, main.ticket_owner, lambda: owner)
    monkeypatch.setitem(main.app.dependency_overrides, main.get_db_connection, lambda: object())

    def no_storage():
        pytest.fail("Form confirmation reached draft storage")

    monkeypatch.setattr(main, "get_rate_store", no_storage)
    response = TestClient(main.app).post(
        f"/tickets/{uuid4()}/confirm", json={"revision": str(uuid4()), "confirm": True}
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "Use chat approval for this workspace."}


def test_assistance_prefills_only_valid_explicit_values():
    issue = ticket_assist.masked_issue(
        "Duplicate charge on my invoice. Email me at me@example.com."
    )
    llm = FakeLLM(
        '{"topic_id":"billing_refund","fields":{"subject":"Duplicate charge",'
        '"invoice_number":"INV-999","reason":"duplicate","region":"R2",'
        '"email":"me@example.com","description":"Made-up issue","auth_method":null}}'
    )
    draft = ticket_assist.propose_draft(llm, issue)
    assert draft.topic_id == "billing_refund"
    assert draft.fields == {"subject": "Duplicate charge", "description": issue}
    assert "me@example.com" not in issue


def test_assistance_schema_uses_catalog_topics_without_locked_fields():
    schema = ticket_assist.draft_response_format()["json_schema"]["schema"]
    assert set(schema["properties"]["topic_id"]["enum"]) == {*tickets.catalog()[1], None}
    fields = schema["properties"]["fields"]
    assert set(fields["required"]) == set(fields["properties"])
    assert not {"email", "region", "description"} & fields["properties"].keys()


@pytest.mark.parametrize(
    ("issue", "topic"),
    [
        ("My profile details changed overnight and I suspect an intruder.", "security_concern"),
        ("Someone accessed my account. Please leave this as a draft.", "security_concern"),
        ("Someone hijacked my account.", "security_concern"),
        ("Account changes I did not make appeared overnight.", "security_concern"),
        ("There are changes to my profile I didn't authorize.", "security_concern"),
        ("I was billed twice and a rollout is failing. Either issue could be first.", None),
        ("A release failed and I got an extra charge. Start with billing.", "billing_refund"),
        ("We were charged twice and the deployment crashes. Fix the deploy first.", "app_error"),
        ("Billed twice and the deployment failed. Don't prioritize billing.", None),
    ],
)
def test_clear_routing_exceptions_do_not_depend_on_model_output(issue, topic):
    class NoModel:
        def chat(self, messages):
            pytest.fail("Routing override reached the model")

    draft = ticket_assist.propose_draft(NoModel(), issue)
    assert (draft.topic_id if draft else None) == topic
    if draft:
        assert draft.fields == {"description": issue}


@pytest.mark.parametrize(
    ("issue", "topic"),
    [
        ("No unauthorized sign-ins. My password reset link expired.", "login_access"),
        ("No account changes I did not make. My password reset link expired.", "login_access"),
        ("The app Invoice Viewer crashes after the deployment.", "app_error"),
        ("How can I prevent someone accessing my account?", "security_concern"),
    ],
)
def test_negated_and_incidental_terms_leave_routing_to_model(issue, topic):
    assert ticket_assist.route_override(issue) is None
    draft = ticket_assist.propose_draft(
        FakeLLM(json.dumps({"topic_id": topic, "fields": {}})), issue
    )
    assert draft.topic_id == topic


@pytest.mark.parametrize("first_finish", ["length", "stop"])
def test_assistance_retries_topic_without_using_the_first_draft_fields(first_finish):
    class RetryModel:
        finish_reason = None

        def chat(self, messages, *, max_tokens=None):
            if max_tokens is None:
                self.finish_reason = first_finish
                return '{"topic_id":null,"fields":{"subject":"A charge"}}'
            assert set(self.response_format["json_schema"]["schema"]["properties"]) == {"topic_id"}
            self.finish_reason = "stop"
            return '{"topic_id":"billing_refund"}'

    draft = ticket_assist.propose_draft(RetryModel(), "A charge appeared twice.")
    assert draft.topic_id == "billing_refund"
    assert draft.fields == {"description": "A charge appeared twice."}


@pytest.mark.parametrize(
    ("issue", "proposal", "expected"),
    [
        ("Our staging app won't start", "staging", None),
        ("My app crashed in staging", "crashed", None),
        ("The app had a deployment error", "deployment error", None),
        ("App name: Test App. It fails.", "Test App", None),
        ("App name: dev. It fails.", "dev", None),
        ("The app ClearLake crashes during startup", "ClearLake", "ClearLake"),
        ("Service name: orchard-api. Deploys fail.", "orchard-api", "orchard-api"),
        ('The app "River Charts" returns 503.', "River Charts", "River Charts"),
        ('The app "River Charts" returns 503.', "River", None),
    ],
)
def test_assisted_app_name_requires_a_named_app(issue, proposal, expected):
    llm = FakeLLM(json.dumps({"topic_id": "app_error", "fields": {"app_name": proposal}}))
    draft = ticket_assist.propose_draft(llm, issue)
    assert draft.fields.get("app_name") == expected


@pytest.mark.parametrize("name", ["Test App", "dev", "staging"])
def test_user_entered_app_name_survives_draft_read(name):
    owner = tickets.TicketOwner(uuid4(), "R1", "test@example.com")
    old = {
        "topic_id": "app_error",
        "revision": str(uuid4()),
        "frozen": False,
        "follow_ups": 0,
        "fields": {"app_name": name, "environment": "staging"},
    }
    draft = tickets.public_draft(uuid4(), old, owner)
    assert draft["fields"] == old["fields"]
    assert "app_name" not in draft["missing_fields"]


@pytest.mark.parametrize(
    "reply",
    [
        "invalid json",
        '{"topic_id":null,"fields":{}}',
        '{"topic_id":"invented","fields":{}}',
        '{"topic_id":"other","fields":{},"submit":true}',
    ],
)
def test_assistance_falls_back_on_unknown_or_invalid_proposal(reply):
    assert ticket_assist.propose_draft(FakeLLM(reply), "Something went wrong.") is None


@pytest.mark.parametrize(
    "message",
    ["Authorization: Bearer test-token", "password: test-value", "Card 4111 1111 1111 1111"],
)
def test_assistance_blocks_credentials_before_generation(message):
    with pytest.raises(main.HTTPException, match="Please don't include card numbers or keys"):
        ticket_assist.masked_issue(message)


def test_assistance_removes_verification_code_and_keeps_ticket_issue():
    issue, removed = ticket_assist.masked_issue_with_notice("I cannot sign in; code is 654321.")
    assert removed is True
    assert "sign in" in issue
    assert "654321" not in issue
    assert (
        ticket_assist.CODE_NOTICE
        == "I removed the code you shared. Never share verification codes."
    )


@pytest.mark.parametrize("code_phrase", ["code is: 123456", "code: 123456", "code is 123456"])
def test_assistance_removes_code_with_optional_connector(code_phrase):
    issue, removed = ticket_assist.masked_issue_with_notice(f"I cannot sign in; {code_phrase}.")
    assert removed
    assert "123456" not in issue
    assert "sign in" in issue


def test_assistance_does_not_remove_unrelated_numbers_after_code_mention():
    issue, removed = ticket_assist.masked_issue_with_notice(
        "I need a verification code for order 123456 and invoice 876543."
    )
    assert not removed
    assert "order 123456" in issue
    assert "invoice 876543" in issue


def test_single_assist_continues_without_code_and_returns_notice(monkeypatch):
    owner = tickets.TicketOwner(uuid4(), "R1", "owner@example.test", "wix")
    observed = {}
    monkeypatch.setattr(main, "enabled_tenant_tool", lambda *args: None)
    monkeypatch.setattr(main, "get_rate_store", lambda: object())
    monkeypatch.setattr(main, "answer_retry_after", lambda *args: None)
    monkeypatch.setattr(main.ChatLLM, "from_env", lambda: FakeLLM(""))
    monkeypatch.setattr(ticket_assist, "draft_response_format", lambda **kwargs: {})

    def propose(llm, issue, tenant_id):
        observed["issue"] = issue
        return tickets.DraftInput(topic_id="account_access", fields={"description": issue})

    monkeypatch.setattr(ticket_assist, "propose_draft", propose)
    monkeypatch.setattr(
        tickets, "create_draft", lambda store, owner, proposal, assisted: proposal.model_dump()
    )
    result = main.assist_ticket(
        ticket_assist.AssistanceRequest(message="I cannot sign in; code is 654321."), owner
    )
    assert result["reply"] == ticket_assist.CODE_NOTICE
    assert result["draft"] is not None
    assert "654321" not in str(result) + observed["issue"]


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
                    "INSERT INTO users (id,email,password_hash,home_region,tenant_id) VALUES (%s,%s,'fixture',%s,%s)",
                    (user.user_id, user.email, user.region, user.tenant_id),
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
            assert ticket["queue"] == "billing_r1"
            assert ticket["fields"] == {"invoice_number": "INV-42"}
            assert confirm(review, owner).json()["id"] == ticket["id"]
            assert client.get(path, headers=auth(owner)).status_code == 404
            assert len(listed(owner)) == 1
            assert listed(peer) == []
            r2_draft = create(regional_peer, fields)
            assert confirm(r2_draft, regional_peer).json()["queue"] == "billing_r2"

            llm = FakeLLM('{"topic_id":"billing_refund","fields":{}}')
            monkeypatch.setattr(main.ChatLLM, "from_env", lambda: llm)
            monkeypatch.setattr(main, "answer_retry_after", lambda *args: 0)
            assisted = client.post(
                "/tickets/assist", headers=auth(peer), json={"message": "I need a refund."}
            )
            assert assisted.status_code == 200
            draft = assisted.json()["draft"]
            cleanup.append(tickets.draft_key(peer, draft["id"]))
            assert draft["next_question"]["field"] == "invoice_number"
            follow_up = f"/tickets/drafts/{draft['id']}/follow-up"
            reply = {"revision": draft["revision"], "value": "INV-57"}
            assert client.post(follow_up, headers=auth(owner), json=reply).status_code == 404
            assert client.post(follow_up, headers=auth(peer, "R2"), json=reply).status_code == 401
            assert confirm(draft, peer).status_code == 422
            updated = client.post(follow_up, headers=auth(peer), json=reply).json()
            assert updated["next_question"]["field"] == "subject"
            assert client.post(follow_up, headers=auth(peer), json=reply).status_code == 409
            finished = client.post(
                follow_up,
                headers=auth(peer),
                json={"revision": updated["revision"], "value": "Billing refund"},
            ).json()
            assert finished["missing_fields"] == [] and finished["next_question"] is None
            assert (
                client.post(
                    follow_up, headers=auth(peer), json={**reply, "revision": finished["revision"]}
                ).status_code
                == 409
            )
            assert listed(peer) == []
            assert confirm(finished, peer, False).status_code == 422
            submitted = confirm(finished, peer)
            assert submitted.status_code == 200
            assert submitted.json()["fields"] == {"invoice_number": "INV-57"}

            llm.reply = '{"topic_id":"app_error","fields":{"app_name":"staging"}}'
            affected = client.post(
                "/tickets/assist", headers=auth(peer), json={"message": "The staging deploy fails."}
            ).json()["draft"]
            cleanup.append(tickets.draft_key(peer, affected["id"]))
            assert affected["next_question"]["field"] == "app_name"
            follow_up = f"/tickets/drafts/{affected['id']}/follow-up"
            assert confirm(affected, peer).status_code == 422
            app_reply = {"revision": affected["revision"], "value": "Test App"}
            named = client.post(follow_up, headers=auth(peer), json=app_reply)
            assert named.status_code == 200, named.text
            assert named.json()["fields"]["app_name"] == "Test App"
            assert named.json()["revision"] != affected["revision"]
            assert named.json()["next_question"]["field"] == "subject"

            manual = client.post(
                "/tickets/drafts",
                headers=auth(peer),
                json={
                    "topic_id": "app_error",
                    "fields": {"app_name": "dev", "subject": "Deploy", "description": "Fails."},
                },
            )
            assert manual.status_code == 201, manual.text
            manual_draft = manual.json()
            cleanup.append(tickets.draft_key(peer, manual_draft["id"]))
            assert manual_draft["fields"]["app_name"] == "dev"
            assert manual_draft["missing_fields"] == []
            assert confirm(manual_draft, peer, False).status_code == 422
            assert len(listed(peer)) == 1
            submitted = confirm(manual_draft, peer)
            assert submitted.status_code == 200, submitted.text
            assert submitted.json()["fields"]["app_name"] == "dev"
        finally:
            ids = [user.user_id for user in owners]
            db.execute("DELETE FROM tickets WHERE owner_user_id = ANY(%s)", (ids,))
            db.execute("DELETE FROM users WHERE id = ANY(%s)", (ids,))
            if cleanup:
                store.delete(*cleanup)
