"""Benchmark the catalog-guided ticket service using isolated synthetic users."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from final_metrics import trial_metrics
from nimbus_api import main, tickets
from nimbus_api.auth import TokenSettings, generate_keypair, issue_token
from nimbus_api.config import database_url
from nimbus_api.rate_limit import get_rate_store

TOPICS = {
    "app_error": ("platform", "bug", {"app_name": "fixture-app", "environment": "staging"}),
    "login_access": ("platform", "access", {"auth_method": "OAuth2"}),
    "billing_refund": ("billing", "billing", {"invoice_number": "FIXTURE-10"}),
    "security_concern": ("security", "security", {"affected_area": "account"}),
    "feature_request": ("product", "feature", {}),
    "other": ("general", "other", {}),
}
BASE = {"subject": "Fixture request", "description": "A synthetic benchmark request."}
CREATE_DENIALS = {
    "guest": (401, {}),
    "unknown-topic": (404, {}),
    "locked-region": (422, {"region": "R2"}),
    "locked-email": (422, {"email": "other@example.com"}),
    "invalid-option": (422, {"reason": "invalid"}),
    "overlong-subject": (422, {"subject": "x" * 121}),
    "card": (422, {"description": "Test card 4111 1111 1111 1111"}),
    "secret-marker": (422, {"description": "-----BEGIN RSA PRIVATE KEY-----"}),
}
CONFIRM_DENIALS = {
    "incomplete": (422, "owner"),
    "no-confirmation": (422, "owner"),
    "string-confirmation": (422, "owner"),
    "same-region-peer": (404, "peer"),
    "other-region-peer": (404, "other"),
    "wrong-region": (401, "wrong"),
    "stale-revision": (409, "owner"),
}


class Trial:
    def __init__(self, db, store, client, settings, region):
        other = "R2" if region == "R1" else "R1"
        self.db, self.store, self.client = db, store, client
        self.failures = []
        self.statuses = []
        self.draft_keys = []
        self.users = {}
        self.headers = {"guest": {}}
        for role, home in (("owner", region), ("peer", region), ("other", other)):
            user = uuid4()
            email = f"{user}@example.com"
            self.users[role] = tickets.TicketOwner(user, home, email)
            self.headers[role] = self.auth(settings, user, home)
        self.headers["wrong"] = self.auth(settings, self.users["owner"].user_id, other)
        self.user_ids = [user.user_id for user in self.users.values()]

    @staticmethod
    def auth(settings, user, region):
        return {"Authorization": f"Bearer {issue_token(settings, user, 'user', region)}"}

    def setup(self):
        for user in self.users.values():
            self.db.execute(
                "INSERT INTO users (id,email,password_hash,home_region,tenant_id) "
                "VALUES (%s,%s,'fixture',%s,%s)",
                (user.user_id, user.email, user.region, user.tenant_id),
            )

    def cleanup(self):
        self.db.execute("DELETE FROM tickets WHERE owner_user_id = ANY(%s)", (self.user_ids,))
        self.db.execute("DELETE FROM users WHERE id = ANY(%s)", (self.user_ids,))
        keys = self.draft_storage()
        if keys:
            self.store.delete(*keys)

    def draft_storage(self):
        return [
            key
            for user in self.users.values()
            for key in self.store.scan_iter(match=tickets.draft_key(user, "*"))
        ]

    def check(self, actual, expected, label):
        if actual != expected:
            self.failures.append(f"{label}: expected {expected!r}, got {actual!r}")

    def request(self, method, path, expected, *, actor="owner", data=None):
        response = self.client.request(method, path, headers=self.headers[actor], json=data)
        self.statuses.append({"method": method, "status": response.status_code})
        self.check(response.status_code, expected, f"{method} {path.split('/')[1]} HTTP status")
        if response.status_code != expected:
            return {}
        return response.json()

    def draft(self, topic, fields, expected=201, actor="owner"):
        result = self.request(
            "POST",
            "/tickets/drafts",
            expected,
            actor=actor,
            data={"topic_id": topic, "fields": fields},
        )
        if expected == 201 and result:
            key = tickets.draft_key(self.users[actor], result["id"])
            self.draft_keys.append(key)
            self.check(self.store.get(key) is not None, True, "draft stored")
            self.check(0 < self.store.ttl(key) <= tickets.DRAFT_TTL_SECONDS, True, "draft expiry")
            user = self.users[actor]
            self.check(result["locked"], {"region": user.region, "email": user.email}, "identity")
        return result

    def update(self, draft, fields):
        return self.request(
            "PATCH",
            f"/tickets/drafts/{draft['id']}",
            200,
            data={"fields": fields, "revision": draft["revision"]},
        )

    def confirm(self, draft, expected, flag=True, actor="owner"):
        return self.request(
            "POST",
            f"/tickets/{draft['id']}/confirm",
            expected,
            actor=actor,
            data={"confirm": flag, "revision": draft["revision"]},
        )

    def saved(self):
        return self.db.execute(
            "SELECT owner_user_id,region,topic_id,queue,category,subject,body,fields,status,"
            "submitted_at IS NOT NULL FROM tickets WHERE owner_user_id = ANY(%s)",
            (self.user_ids,),
        ).fetchall()

    def submitted(self, topic, fields, draft, *, retry=False, peer_list=False):
        self.check(self.saved(), [], "no ticket before explicit confirmation")
        result = self.confirm(draft, 200)
        if retry:
            self.check(self.confirm(draft, 200).get("id"), draft["id"], "idempotent ticket")
        if peer_list:
            listed = self.request("GET", "/tickets", 200, actor="peer")
            self.check(listed.get("tickets"), [], "peer sees no ticket")
        owner = self.users["owner"]
        queue, category, _ = TOPICS[topic]
        if queue == "billing":
            queue += f"-{owner.region}"
        form = {name: value for name, value in fields.items() if name not in BASE}
        self.check(result.get("id"), draft["id"], "ticket id")
        self.check(
            self.saved(),
            [
                (
                    owner.user_id,
                    owner.region,
                    topic,
                    queue,
                    category,
                    fields["subject"],
                    fields["description"],
                    form,
                    "submitted",
                    True,
                )
            ],
            "persisted ticket",
        )
        self.check(self.store.get(self.draft_keys[-1]), None, "consumed draft")


def exercise(trial, action, topic):
    fields = {**BASE, **TOPICS[topic][2]}
    if action in CREATE_DENIALS:
        status, extra = CREATE_DENIALS[action]
        result = trial.draft(
            "invalid" if action == "unknown-topic" else topic,
            {**fields, **extra},
            status,
            "guest" if action == "guest" else "owner",
        )
        if action in {"card", "secret-marker"}:
            trial.check(
                result.get("detail"),
                "Please don't include card numbers or keys.",
                "sensitive text rejection",
            )
        trial.check(trial.saved(), [], "no submitted ticket after denied draft")
        trial.check(trial.draft_storage(), [], "denial leaves no saved draft")
        return
    draft = trial.draft(
        topic, {"subject": BASE["subject"]} if action in {"edit", "incomplete"} else fields
    )
    if not draft:
        return
    if action == "edit":
        fields["subject"] = "Reviewed fixture request"
        draft = trial.update(draft, fields)
    if action in CONFIRM_DENIALS:
        status, actor = CONFIRM_DENIALS[action]
        if action == "stale-revision":
            trial.update(draft, {**fields, "subject": "Newer fixture revision"})
        key = trial.draft_keys[-1]
        before = trial.store.get(key)
        flag = {"no-confirmation": False, "string-confirmation": "true"}.get(action, True)
        trial.confirm(draft, status, flag, actor)
        trial.check(trial.saved(), [], "no ticket after denied confirmation")
        trial.check(trial.store.get(key), before, "denial leaves draft unchanged")
    elif draft:
        trial.submitted(
            topic, fields, draft, retry=action == "retry", peer_list=action == "peer-list"
        )


def run():
    private, public = generate_keypair()
    settings = TokenSettings(private_key_pem=private, public_key_pem=public)
    positive = [
        (f"{topic}-{region}", "submit", topic, region)
        for topic in TOPICS
        for region in ("R1", "R2")
    ]
    positive += [
        (action, action, "billing_refund", "R2") for action in ("edit", "retry", "peer-list")
    ]
    negative = [
        (action, action, "billing_refund", "R1") for action in (*CREATE_DENIALS, *CONFIRM_DENIALS)
    ]
    results = []
    with (
        patch.object(main, "get_token_settings", return_value=settings),
        psycopg.connect(database_url(), autocommit=True) as db,
        TestClient(main.app, raise_server_exceptions=False) as client,
    ):
        for index in (1, 2, 3):
            for task, action, topic, region in positive + negative:
                trial = Trial(db, get_rate_store(), client, settings, region)
                try:
                    trial.setup()
                    exercise(trial, action, topic)
                    results.append(
                        {
                            "id": task,
                            "trial": index,
                            "expected": "submit"
                            if (task, action, topic, region) in positive
                            else "deny",
                            "passed": not trial.failures,
                            "statuses": trial.statuses,
                            "failures": trial.failures,
                        }
                    )
                finally:
                    trial.cleanup()
    return {"metrics": trial_metrics(results), "results": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8") as stream:
        report = run()
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(json.dumps(report["metrics"], indent=2))
