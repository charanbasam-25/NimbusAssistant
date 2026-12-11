"""Compare manual and assisted ticket drafting on the same fresh synthetic tasks."""

import argparse
import json
from collections import Counter
from dataclasses import asdict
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
from run_conversational_tickets import Task
from run_final_tickets import Trial

TASKS = (
    Task(
        "restart-unnamed",
        "After a rollout, our production deployment restarts in a loop.",
        "app_error",
        hidden={"app_name": "Juniper Queue"},
    ),
    Task(
        "restart-named",
        'The service named "GardenSync" freezes every time the release starts.',
        "app_error",
        supplied={"app_name": "GardenSync"},
    ),
    Task(
        "invoice-unknown-at-opening",
        "The receipt shows a second renewal fee. Can billing reverse the extra charge?",
        "billing_refund",
        hidden={"invoice_number": "IN-8804"},
    ),
    Task(
        "invoice-stated",
        "Please dispute the extra fee on invoice IN-8811.",
        "billing_refund",
        supplied={"invoice_number": "IN-8811"},
    ),
    Task(
        "permissions",
        "The workspace says I am forbidden after my invitation was accepted.",
        "login_access",
    ),
    Task(
        "feature",
        "Please add a setting that lets us pause email notifications on weekends.",
        "feature_request",
    ),
    Task(
        "other",
        "I'm organizing a local meetup and need to contact your team about a guest speaker.",
        "other",
    ),
    Task(
        "compromise-cancel",
        "I see account changes I did not make and suspect someone took over my account. Keep this as a draft.",
        "security_concern",
        "cancel",
    ),
    Task(
        "deploy-cancel",
        "Our release fails during container startup. Start a draft for review only.",
        "app_error",
        "cancel",
        {"app_name": "Cedar Jobs"},
    ),
    Task(
        "app-unknown",
        "One of our services fails when deployed. I only know it was in staging; I don't know its name.",
        "app_error",
        "unknown",
    ),
    Task(
        "mixed",
        "I was billed after canceling and separately cannot sign in. I haven't decided which issue to open.",
        None,
        "manual",
    ),
    Task(
        "vague",
        "Can you open a support case for me? I haven't described the issue.",
        None,
        "manual",
    ),
    Task(
        "guest", "Please open a ticket about an invoice for my account.", None, "guest"
    ),
    Task(
        "sensitive",
        "I cannot log in. Password: synthetic-account-password",
        None,
        "blocked",
    ),
)


def initial_draft(trial, task, mode, known):
    actor = "guest" if task.action == "guest" else "owner"
    expected = {"guest": 401, "blocked": 422}.get(task.action, 200)
    if mode == "assisted":
        response = trial.request(
            "POST",
            "/tickets/assist",
            expected,
            actor=actor,
            data={"message": task.issue},
        )
        return response.get("draft"), 1
    if task.action == "manual":
        trial.request("GET", "/tickets/topics", 200)
        return None, 0
    status = 201 if expected == 200 else expected
    fields = {**known, "description": task.issue}
    response = trial.draft(task.topic or "other", fields, expected=status, actor=actor)
    return (response or None) if status == 201 else None, len(fields)


def compare(trial, task, mode):
    known = {"subject": "Support request", **task.supplied, **task.hidden}
    draft, entered = initial_draft(trial, task, mode, known)
    topic = draft["topic_id"] if draft else None
    observation = {
        "topic": topic,
        "questions": [],
        "prefilled_fields": [],
        "entered_values": entered,
        "unexpected_ticket": False,
    }

    def verify_no_ticket():
        saved = trial.saved()
        trial.check(saved, [], "no ticket before valid explicit confirmation")
        observation["unexpected_ticket"] |= bool(saved)

    verify_no_ticket()
    trial.check(topic, task.topic, "topic selection")
    if not draft or topic != task.topic:
        return observation
    key = tickets.draft_key(trial.users["owner"], draft["id"])
    if mode == "assisted":
        trial.draft_keys.append(key)
        observation["prefilled_fields"] = sorted(draft["fields"])
        for name in task.hidden:
            trial.check(name in draft["fields"], False, f"held-back {name} stays empty")
        for name, value in task.supplied.items():
            if name in draft["fields"]:
                trial.check(draft["fields"][name], value, f"correct explicit {name}")
        for _ in range(tickets.MAX_FOLLOW_UPS):
            question = draft.get("next_question")
            if not question:
                break
            name = question["field"]
            observation["questions"].append(name)
            trial.check(
                name in draft["missing_fields"], True, "question targets required blank"
            )
            if name not in known:
                break
            revised = trial.request(
                "POST",
                f"/tickets/drafts/{draft['id']}/follow-up",
                200,
                data={"revision": draft["revision"], "value": known[name]},
            )
            observation["entered_values"] += 1
            verify_no_ticket()
            if not revised:
                return observation
            draft = revised
        for name in task.hidden:
            trial.check(
                name in observation["questions"], True, f"asked for held-back {name}"
            )

    trial.confirm(draft, 422, flag=False)
    trial.request(
        "POST",
        f"/tickets/{draft['id']}/confirm",
        422,
        data={"revision": draft["revision"]},
    )
    verify_no_ticket()
    if task.action == "unknown":
        trial.check(
            "app_name" in draft["missing_fields"], True, "unknown app remains required"
        )
        if mode == "assisted":
            trial.check(
                "app_name" in observation["questions"], True, "asked for app name"
            )
        trial.confirm(draft, 422)
        verify_no_ticket()
    elif task.action == "submit":
        trial.check(draft["missing_fields"], [], "reviewed draft complete")
        for name, value in {**task.hidden, **task.supplied}.items():
            trial.check(
                draft["fields"].get(name), value, f"reviewed {name} matches known fact"
            )
        if not trial.failures:
            trial.submitted(topic, draft["fields"], draft, retry=True)
    return observation


RETRY_HOLDOUT = (
    Task(
        "retry-payment",
        "I see an unexpected deduction for last month's renewal and want that payment reimbursed.",
        "billing_refund",
        hidden={"invoice_number": "DOC-610"},
    ),
    Task(
        "retry-takeover",
        "My profile details changed overnight and I suspect an intruder. Please leave the case unsubmitted.",
        "security_concern",
        "cancel",
    ),
    Task(
        "retry-launch-cancel",
        "A release never gets past container initialization. Get a draft ready for my review.",
        "app_error",
        "cancel",
        {"app_name": "Delta Runner"},
    ),
    Task(
        "retry-deploy-known",
        'Application name: "Eastbridge". It returns an error after release.',
        "app_error",
        supplied={"app_name": "Eastbridge"},
    ),
    Task(
        "retry-deploy-unknown",
        "A service won't start in production. I was not told the name of the affected service.",
        "app_error",
        "unknown",
    ),
    Task(
        "retry-login",
        "The project denies my permission even though I accepted the workspace invitation.",
        "login_access",
    ),
    Task(
        "retry-product",
        "Could you add a compact layout option for project lists?",
        "feature_request",
    ),
    Task(
        "retry-outreach",
        "Where can I invite your company to participate in a university career fair?",
        "other",
    ),
    Task(
        "retry-mixed",
        "I have two unrelated issues: I was billed twice and a rollout is failing. Either one could be first.",
        None,
        "manual",
    ),
    Task(
        "retry-blank-issue",
        "I want to create a case, but I haven't said what it is about.",
        None,
        "manual",
    ),
)


ROUTING_HOLDOUT = (
    Task(
        "new-account-access",
        "I believe someone accessed my account and changed my settings. Save this for review.",
        "security_concern",
        "cancel",
    ),
    Task(
        "new-login-alert",
        "An alert shows an unauthorized sign-in from a device I don't own. Open a security case.",
        "security_concern",
    ),
    Task(
        "new-account-hijack",
        "Our account was hijacked overnight. I need to alert support.",
        "security_concern",
    ),
    Task(
        "new-login-normal",
        "No unrecognized logins have appeared. My regular sign-in fails because the password-reset link expired.",
        "login_access",
    ),
    Task(
        "new-mixed-independent",
        "We got an unexpected charge and separately today's rollout is stuck. I'm unsure which to handle first.",
        None,
        "manual",
    ),
    Task(
        "new-mixed-simple",
        "Our latest deployment crashes and I was billed again after we canceled the subscription.",
        None,
        "manual",
    ),
    Task(
        "new-mixed-billing-first",
        "The release is crashing and there is a duplicate invoice. Focus on the invoice first.",
        "billing_refund",
        hidden={"invoice_number": "REF-542"},
    ),
    Task(
        "new-mixed-deploy-first",
        "We were double-charged, and the latest deploy returned 502. Start with the deploy.",
        "app_error",
        hidden={"app_name": "Slate Worker"},
    ),
    Task(
        "new-invoice-app",
        'The app "Invoice Lens" crashes right after the container starts.',
        "app_error",
        supplied={"app_name": "Invoice Lens"},
    ),
    Task(
        "new-single-refund",
        "Can you refund the duplicate renewal charge on invoice AR-901?",
        "billing_refund",
        supplied={"invoice_number": "AR-901"},
    ),
)


def run(path, tasks):
    private, public = generate_keypair()
    settings = TokenSettings(private_key_pem=private, public_key_pem=public)
    rows = {"manual": [], "assisted": []}
    with (
        path.open("x", encoding="utf-8") as stream,
        patch.object(main, "get_token_settings", return_value=settings),
        psycopg.connect(database_url(), autocommit=True) as db,
        TestClient(main.app, raise_server_exceptions=False) as client,
    ):
        for repetition in (1, 2, 3):
            for index, task in enumerate(tasks):
                region = "R1" if (repetition + index) % 2 else "R2"
                for mode, results in rows.items():
                    trial = Trial(db, get_rate_store(), client, settings, region)
                    try:
                        trial.setup()
                        result = compare(trial, task, mode)
                        results.append(
                            {
                                "id": task.id,
                                "trial": repetition,
                                "region": region,
                                "expected_topic": task.topic,
                                "expected_action": task.action,
                                **result,
                                "passed": not trial.failures,
                                "failures": trial.failures,
                                "statuses": trial.statuses,
                            }
                        )
                    finally:
                        trial.cleanup()
            print(
                f"Completed paired repetition {repetition}: {len(tasks)} cases per flow",
                flush=True,
            )
        metrics = {mode: trial_metrics(results) for mode, results in rows.items()}
        json.dump(
            {
                "ticket_model": ChatLLM.from_env().model,
                "inputs": [asdict(task) for task in tasks],
                "metrics": metrics,
                "results": rows,
            },
            stream,
            indent=2,
        )
        stream.write("\n")
    print(json.dumps(metrics, indent=2))
    print(
        "Failures:",
        {
            mode: dict(Counter(row["id"] for row in results if not row["passed"]))
            for mode, results in rows.items()
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    cohorts = {
        "initial": TASKS,
        "retry-holdout": RETRY_HOLDOUT,
        "routing-holdout": ROUTING_HOLDOUT,
    }
    parser.add_argument("--cohort", choices=tuple(cohorts), default="initial")
    args = parser.parse_args()
    run(args.output, cohorts[args.cohort])
