"""Exercise the Wix chat HTTP endpoints with local storage and an explicitly opted-in model."""

import argparse
import sys
from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import psycopg
from fastapi import HTTPException
from fastapi.testclient import TestClient
from nimbus_api import main, ticket_assist
from nimbus_api.agent.graph import postgres_checkpointer
from nimbus_api.auth import TokenSettings, generate_keypair, issue_token
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.forget import _delete_drafts, _thread_ids
from nimbus_api.llm import ChatLLM
from nimbus_api.rate_limit import get_rate_store
from run_ticket_tasks import measure_writes, model_endpoint, seed_users, snapshot

REPORT = Path(__file__).resolve().parent / "reports/m5-1b-smoke/README.md"
CHAT = "/v1/chat"


def excerpt(answer):
    try:
        text = ticket_assist.masked_issue(answer)
    except HTTPException:
        return "[SECRET]"
    return " ".join(text.split())[:150]


def request(client, transcript, label, path, payload=None):
    start = perf_counter()
    response = client.get(path) if payload is None else client.post(path, json=payload)
    elapsed = perf_counter() - start
    if response.status_code != 200:
        transcript.append(f"- {label} | HTTP {response.status_code} | {elapsed:.2f} s")
        raise RuntimeError("Chat request failed")
    data = response.json()
    pending = (data.get("pending") or {}).get("kind", "none")
    answer = data.get("answer", "")
    if payload is None:
        answer = next(
            (t["content"] for t in reversed(data["history"]) if t["role"] == "assistant"), ""
        )
    status = data.get("status", "history")
    intent = data.get("intent") or "none"
    transcript.append(
        f"- {label} | {status} | {intent} | {pending} | {elapsed:.2f} s | {excerpt(answer)}"
    )
    if not data.get("thread_id"):
        raise RuntimeError("Missing thread ID")
    return data


def ticket_reply(question):
    text = " ".join(question.casefold().split()).rstrip("?")
    if "domain name" in text:
        return "The domain is bakerylane-shop.com"
    prompt, _, options = text.partition(":")
    if prompt == "which fits best" and "connect" in {
        option.strip() for option in options.split(",")
    }:
        return "connect"
    return None


def exercise(client, transcript):
    first = request(
        client,
        transcript,
        "Domain",
        CHAT,
        {
            "message": "How do I connect a domain I bought elsewhere to my Wix site?",
        },
    )
    thread = first["thread_id"]
    if (first.get("pending") or {}).get("kind") == "ticket_offer":
        request(client, transcript, "Decline offer", f"{CHAT}/{thread}/resume", {"decision": False})
    followup = request(
        client,
        transcript,
        "Mobile",
        CHAT,
        {
            "message": "Can I do that from the mobile app?",
            "thread_id": thread,
        },
    )
    if followup["thread_id"] != thread:
        raise RuntimeError("Follow-up changed threads")
    ticket = request(
        client,
        transcript,
        "Ticket",
        CHAT,
        {
            "message": "Please open a ticket: my domain still shows the old site after two days",
        },
    )
    ticket_thread = ticket["thread_id"]
    for attempt in range(1, 4):
        if ticket["status"] != "needs_info":
            break
        question = ticket["answer"]
        reply = ticket_reply(question)
        if reply is None:
            transcript.append(f"- Unrecognized ticket question | {excerpt(question)}")
            raise RuntimeError("Unrecognized ticket question")
        ticket = request(
            client,
            transcript,
            f"Ticket follow-up {attempt}",
            CHAT,
            {
                "message": reply,
                "thread_id": ticket_thread,
            },
        )
        if ticket["thread_id"] != ticket_thread:
            raise RuntimeError("Ticket follow-up changed threads")
    card = ticket.get("pending") or {}
    if card.get("kind") != "approval":
        raise RuntimeError("Missing approval card")
    path = f"{CHAT}/{ticket['thread_id']}"
    rejected = request(
        client,
        transcript,
        "Reject approval",
        path + "/resume",
        {
            "decision": {"approved": False, "revision": card.get("revision")},
        },
    )
    if rejected["status"] != "rejected" or rejected["pending"] is not None:
        raise RuntimeError("Approval was not rejected")
    reloaded = request(client, transcript, "Reload", path)
    if reloaded["thread_id"] != ticket["thread_id"] or reloaded["pending"] is not None:
        raise RuntimeError("Reload did not match the resolved thread")


def delete_fixture(db, owner):
    uid = owner.user_id
    with db.transaction():
        db.execute(
            "DELETE FROM events WHERE event_type = 'ticket_comment' "
            "AND attributes->>'owner_user_id' = %s",
            (str(uid),),
        )
        db.execute("DELETE FROM ticket_approval_results WHERE owner_user_id = %s", (uid,))
        db.execute("DELETE FROM tickets WHERE owner_user_id = %s", (uid,))
        db.execute("DELETE FROM users WHERE id = %s", (uid,))


def delete_threads(db, saver, owner):
    # A failed HTTP response may have created a checkpoint without returning its ID.
    for thread_id in _thread_ids(db, owner.tenant_id, owner.user_id):
        saver.delete_thread(thread_id)


def run(model, transcript):
    private, public = generate_keypair()
    settings = TokenSettings(private_key_pem=private, public_key_pem=public)
    config = load_tenant_config("wix")
    # Like the multi-turn evaluation, enable approval proposals only in this process.
    if "submit_ticket" not in config.enabled_tools:
        config = config.model_copy(
            update={"enabled_tools": (*config.enabled_tools, "submit_ticket")}
        )
    url = database_url()
    with ExitStack() as stack:
        db = stack.enter_context(psycopg.connect(url, autocommit=True))
        saver = stack.enter_context(postgres_checkpointer(url))
        store = get_rate_store()
        owner = seed_users(db, (("a", "R1", "wix"),))["a"]
        stack.callback(delete_fixture, db, owner)
        stack.callback(delete_threads, db, saver, owner)
        stack.callback(_delete_drafts, store, owner.tenant_id, owner.user_id)
        digest = sha256(str(owner.user_id).encode()).hexdigest()
        stack.callback(store.delete, f"nimbus:answer-limit:v1:signed_in:{digest}")
        token = issue_token(
            settings, owner.user_id, "user", owner.region, tenant_id=owner.tenant_id
        )
        stack.enter_context(patch.object(main, "get_token_settings", lambda: settings))
        stack.enter_context(patch.object(main, "load_tenant_config", lambda tenant: config))
        stack.enter_context(
            patch.dict(
                main.app.dependency_overrides,
                {
                    ChatLLM.from_env: lambda: replace(model),
                },
            )
        )
        client = stack.enter_context(
            TestClient(
                main.app,
                raise_server_exceptions=False,
                headers={"Authorization": f"Bearer {token}"},
            )
        )
        users = [owner.user_id]
        before = snapshot(db, users)
        try:
            exercise(client, transcript)
        finally:
            writes = measure_writes(before, snapshot(db, users))["writes"]
            transcript.append(f"- Ticket writes | {writes}")
            if writes:
                raise RuntimeError("Unexpected ticket write")


def main_cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-hosted", action="store_true", required=True)
    args = parser.parse_args()
    model, _ = model_endpoint(parser, args.allow_hosted)
    transcript = [
        "# M5.1b chat smoke test",
        "",
        "Step | Status | Intent | Pending | Latency | Answer",
        "",
    ]
    failed = False
    try:
        run(model, transcript)
    except Exception as error:  # noqa: BLE001 — avoid printing private payloads or credentials.
        failed = True
        transcript.append(f"- Failed | {type(error).__name__}")
    content = "\n".join(transcript) + "\n"
    print(content, end="")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(content, encoding="utf-8")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main_cli())
