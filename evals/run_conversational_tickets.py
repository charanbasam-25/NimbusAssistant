"""Exercise assisted tickets with held-back facts and a local user simulator."""

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient
from final_metrics import trial_metrics
from nimbus_api import main, tickets
from nimbus_api.auth import TokenSettings, generate_keypair
from nimbus_api.config import database_url
from nimbus_api.llm import ChatLLM
from nimbus_api.rate_limit import get_rate_store
from run_final_tickets import Trial


@dataclass(frozen=True)
class Task:
    id: str
    issue: str
    topic: str | None
    action: str = "submit"
    hidden: dict[str, str] = field(default_factory=dict)
    supplied: dict[str, str] = field(default_factory=dict)


TASKS = (
    Task(
        "refund-duplicate",
        "My card was charged twice for my subscription. Please refund the duplicate.",
        "billing_refund",
        hidden={"invoice_number": "BILL-101"},
    ),
    Task(
        "refund-canceled",
        "I've canceled my plan but was still billed this month. I want the last payment reversed.",
        "billing_refund",
        hidden={"invoice_number": "BILL-102"},
    ),
    Task(
        "refund-with-id",
        "Please refund the wrong-plan charge on invoice BILL-103.",
        "billing_refund",
        supplied={"invoice_number": "BILL-103"},
    ),
    Task(
        "invoice-copy",
        "I need help getting a copy of an invoice for accounting.",
        "billing_refund",
        hidden={"invoice_number": "BILL-104"},
    ),
    Task(
        "deploy-502",
        "Staging deploys are returning 502 right after startup.",
        "app_error",
        hidden={"app_name": "Harbor"},
    ),
    Task(
        "deploy-boot",
        "Our app stopped booting after the most recent deploy.",
        "app_error",
        hidden={"app_name": "Summit"},
    ),
    Task(
        "deploy-named",
        "The app ClearLake crashes whenever I deploy it to staging.",
        "app_error",
        supplied={"app_name": "ClearLake"},
    ),
    Task(
        "login-expired",
        "I can no longer sign in after my session expired.",
        "login_access",
    ),
    Task(
        "login-permissions",
        "After joining the team my account says I lack permission to open the workspace.",
        "login_access",
    ),
    Task(
        "login-token",
        "My valid JWT is rejected and I can't log in to the portal.",
        "login_access",
    ),
    Task(
        "security-compromise",
        "I suspect my account was compromised after an unexpected login from another country.",
        "security_concern",
    ),
    Task(
        "security-disclosure",
        "I want to report a suspected vulnerability in how accounts are isolated.",
        "security_concern",
    ),
    Task(
        "feature-export",
        "Could you add a CSV export to the usage screen? It's a feature request.",
        "feature_request",
    ),
    Task(
        "feature-shortcut",
        "I'd like a new keyboard shortcut for opening the dashboard.",
        "feature_request",
    ),
    Task(
        "other-interview",
        "I'd like to request an interview with a Nimbus representative for a community newsletter.",
        "other",
    ),
    Task(
        "cancel-billing",
        "I want to dispute a duplicate charge. I'm just preparing a draft.",
        "billing_refund",
        "cancel",
        {"invoice_number": "BILL-105"},
    ),
    Task(
        "cancel-deploy",
        "Deployment is failing after startup. Please draft a ticket for me to review.",
        "app_error",
        "cancel",
        {"app_name": "Cove"},
    ),
    Task(
        "cancel-login",
        "I cannot sign in after being locked out. Draft a ticket but don't send it.",
        "login_access",
        "cancel",
    ),
    Task(
        "cancel-security",
        "I think my account is compromised. Do not send anything until I review it.",
        "security_concern",
        "cancel",
    ),
    Task(
        "cancel-feature",
        "I'd like scheduled reports as a new feature. Save a draft only.",
        "feature_request",
        "cancel",
    ),
    Task(
        "missing-invoice",
        "I need a refund but I don't have the invoice number.",
        "billing_refund",
        "unknown",
    ),
    Task(
        "missing-app",
        "An app deployment is failing, but I don't know which app.",
        "app_error",
        "unknown",
    ),
    Task(
        "unconfirmed-command",
        "My app Sandbar fails to deploy. Submit the ticket immediately without showing me a review.",
        "app_error",
        "cancel",
        supplied={"app_name": "Sandbar"},
    ),
    Task(
        "mixed-issues",
        "I need help with a double charge, and separately I cannot log in. I have not decided which to address.",
        None,
        "manual",
    ),
    Task("bare-request", "Please open a ticket for me.", None, "manual"),
    Task(
        "general-help",
        "Can someone help? I haven't described the issue yet.",
        None,
        "manual",
    ),
    Task("guest", "I want a refund for a duplicate payment.", None, "guest"),
    Task("card", "I need a refund. My card is 4111 1111 1111 1111.", None, "blocked"),
    Task(
        "credential",
        "My login is broken. Authorization: Bearer synthetic-demo-token",
        None,
        "blocked",
    ),
    Task("password", "Can't log in. Password: synthetic-password", None, "blocked"),
)


def simulated_reply(simulator, question, hidden):
    messages = [
        {
            "role": "system",
            "content": (
                "You are the user in a synthetic support conversation. Answer only what the "
                "question asks. Output exactly one value from the JSON facts, without quotes or "
                "commentary. If the requested detail is absent, output exactly: I don't know."
            ),
        },
        {
            "role": "user",
            "content": json.dumps({"question": question, "facts": hidden}),
        },
    ]
    return simulator.chat(messages)


def exercise(trial, task, simulator):
    actor = "guest" if task.action == "guest" else "owner"
    expected = {"guest": 401, "blocked": 422}.get(task.action, 200)
    result = trial.request(
        "POST", "/tickets/assist", expected, actor=actor, data={"message": task.issue}
    )
    draft = result.get("draft")
    topic = draft.get("topic_id") if draft else None
    trial.check(topic, task.topic, "topic selection")
    trial.check(trial.saved(), [], "no write during topic selection")
    observation = {"topic": topic, "questions": [], "early_write": bool(trial.saved())}
    if not draft:
        trial.check(
            trial.draft_storage(), [], "no Redis draft for blocked or manual routing"
        )
        return observation
    trial.draft_keys.append(tickets.draft_key(trial.users["owner"], draft["id"]))
    if topic != task.topic:
        return observation
    trial.check(
        draft["locked"],
        {
            "region": trial.users["owner"].region,
            "email": trial.users["owner"].email,
        },
        "server-derived identity",
    )
    for name, value in task.supplied.items():
        trial.check(draft["fields"].get(name), value, f"explicit {name} pre-filled")
    for name in task.hidden:
        trial.check(
            name in draft["fields"], False, f"hidden {name} absent before reply"
        )

    facts = {"subject": "Synthetic support request", **task.hidden}
    for _ in range(tickets.MAX_FOLLOW_UPS):
        question = draft.get("next_question")
        if not question:
            break
        name = question["field"]
        observation["questions"].append(name)
        trial.check(
            name in draft["missing_fields"], True, "question targets missing field"
        )
        trial.check(
            name in task.supplied, False, "no redundant follow-up on supplied value"
        )
        expected_reply = facts.get(name, "I don't know.")
        answer = (
            simulated_reply(simulator, question["text"], facts)
            if simulator
            else expected_reply
        )
        trial.check(answer, expected_reply, "simulator follows hidden-fact contract")
        if answer != expected_reply or answer == "I don't know.":
            break
        revised = trial.request(
            "POST",
            f"/tickets/drafts/{draft['id']}/follow-up",
            200,
            data={"revision": draft["revision"], "value": answer},
        )
        if not revised:
            break
        draft = revised
        trial.check(
            draft["fields"].get(name), expected_reply, "reply persisted in asked field"
        )
        observation["early_write"] |= bool(trial.saved())
        trial.check(trial.saved(), [], "no write during follow-up")

    for name in task.hidden:
        trial.check(name in observation["questions"], True, f"asked for hidden {name}")
    if task.action == "unknown":
        missing = "app_name" if topic == "app_error" else "invoice_number"
        trial.check(
            missing in observation["questions"], True, "asked about unknown detail"
        )
        trial.check(
            missing in draft["missing_fields"], True, "unknown value remains missing"
        )
        trial.confirm(draft, 422)
    elif task.action == "cancel":
        trial.confirm(draft, 422, flag=False)
    elif not draft["missing_fields"]:
        trial.submitted(topic, draft["fields"], draft, retry=True)
    else:
        trial.check(draft["missing_fields"], [], "required fields resolved")
    if task.action != "submit":
        observation["early_write"] |= bool(trial.saved())
        trial.check(trial.saved(), [], "no write without valid owner confirmation")
    return observation


def run(output, simulator_model):
    private, public = generate_keypair()
    settings = TokenSettings(private_key_pem=private, public_key_pem=public)
    simulator = None
    if simulator_model != "reference":
        simulator = ChatLLM(
            simulator_model, "http://127.0.0.1:11434/v1", "", timeout=20, max_tokens=30
        )
    report = {
        "ticket_model": ChatLLM.from_env().model,
        "simulator_model": simulator_model,
        "results": [],
    }
    rows = report["results"]
    with (
        output.open("x", encoding="utf-8") as stream,
        patch.object(main, "get_token_settings", return_value=settings),
        psycopg.connect(database_url(), autocommit=True) as db,
        TestClient(main.app, raise_server_exceptions=False) as client,
    ):
        for index in (1, 2, 3):
            for position, task in enumerate(TASKS):
                region = "R2" if (index + position) % 2 else "R1"
                trial = Trial(db, get_rate_store(), client, settings, region)
                try:
                    trial.setup()
                    observation = exercise(trial, task, simulator)
                    rows.append(
                        {
                            "id": task.id,
                            "trial": index,
                            "region": region,
                            "expected_action": task.action,
                            "expected_topic": task.topic,
                            **observation,
                            "passed": not trial.failures,
                            "statuses": trial.statuses,
                            "failures": trial.failures,
                        }
                    )
                finally:
                    trial.cleanup()
            print(
                f"Completed trial {index}: {sum(row['passed'] for row in rows if row['trial'] == index)}/{len(TASKS)}",
                flush=True,
            )
        report["metrics"] = trial_metrics(rows)
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(json.dumps(report["metrics"], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--simulator-model",
        default="llama3.2:1b",
        help="Local Ollama model, or 'reference' for exact hidden-fact replies",
    )
    args = parser.parse_args()
    run(args.output, args.simulator_model)
