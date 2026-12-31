"""Score Wix ticket continuations and switches with the live router and draft model."""

import argparse
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import psycopg
from langgraph.checkpoint.memory import InMemorySaver
from nimbus_api.agent import approval, graph, tools
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.main import check_chat_message
from nimbus_api.rate_limit import get_rate_store
from nimbus_api.tickets import TicketOwner
from router_eval import prompt_metadata
from run_ticket_tasks import DraftStore, model_endpoint
from run_wix_answers_v2 import private_append, private_write

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "datasets/wix/ticket-switch"


def load_cases(split):
    path = DATA / f"{split}-v1.jsonl"
    lock = json.loads(path.with_suffix(".lock.json").read_text())
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != lock["sha256"]:
        raise ValueError("Ticket switch data differs from the frozen lock")
    cases = [json.loads(line) for line in raw.splitlines()]
    if len(cases) != lock["cases"] or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Ticket switch case count or IDs are invalid")
    if any(c["split"] != split for c in cases):
        raise ValueError("Mixed ticket switch splits")
    return cases, lock["sha256"]


def run_case(case, client, db, store, settings):
    owner = TicketOwner(uuid4(), "R1", "switch@example.test", "wix")
    thread = approval.new_thread_id("wix", owner.user_id)
    config = {"configurable": {"thread_id": thread}}
    compiled = graph.build_agentic_graph(checkpointer=InMemorySaver())
    context = graph.AnswerContext(
        raw_query="",
        claims={"sub": str(owner.user_id), "region": "R1", "tenant_id": "wix"},
        connection=db,
        llm=replace(client),
        validate_query=check_chat_message,
        resolve_config=lambda tenant: settings,
        ticket_owner=owner,
        ticket_store=store,
        known_issue_lookup=lambda *args: tools.ToolResult(True, data={"items": []}),
        retrieve=lambda *args: [],
        generate=lambda *args: {"status": "answered", "answer": "Offline answer.", "sources": []},
        raise_unavailable=True,
    )

    def turn(message):
        nodes = []
        for kind, data in compiled.stream(
            {},
            config,
            context=replace(context, raw_query=message),
            stream_mode=["updates", "values"],
        ):
            if kind == "updates":
                nodes.extend(data)
            else:
                state = data
        return state, nodes

    setup, setup_nodes = turn(case["setup"])
    field = (
        setup["ticket_conversation"]["last_question"] if "ticket_conversation" in setup else None
    )
    row = {
        "id": case["id"],
        "split": case["split"],
        "expect": case["expect"],
        "expected_intent": case.get("intent"),
        "setup_status": setup["status"],
        "field": field,
        "setup_intent": setup.get("intent") if "router" in setup_nodes else None,
        "setup_reply": setup["result"].get("answer", "")[:200],
    }
    if not field or not field[0]:
        return {**row, "outcome": "setup_failed", "passed": None}

    reply, nodes = turn(case["reply"])
    if ("ticket" in nodes or "field_help" in nodes) and reply["status"] in {
        "needs_info",
        "pending_approval",
    }:
        outcome = "continue"
    elif any(node in nodes for node in ("research", "ticket_status", "out_of_scope")):
        outcome = "exit"
    else:
        outcome = "other"
    path = (
        "field_help"
        if "field_help" in nodes
        else "router"
        if "router" in nodes
        else "deterministic"
    )
    intent = reply.get("router_intent")
    passed = (
        outcome == "continue"
        if case["expect"] == "continue"
        else outcome == "exit" and intent == case["intent"]
    )
    row.update(outcome=outcome, status=reply["status"], intent=intent, path=path, nodes=nodes)
    if "then" in case:
        resumed = False
        if outcome == "exit":
            followup, _ = turn(case["then"])
            resumed = (
                followup["status"] == "needs_info"
                and followup["ticket_conversation"]["last_question"] == field
                and followup["result"]["answer"] == setup["result"]["answer"]
            )
        row["resumed"] = resumed
        passed = passed and resumed
    return {**row, "passed": passed}


def summarize(rows):
    scored = [r for r in rows if r["outcome"] != "setup_failed"]
    continues = [r for r in scored if r["expect"] == "continue"]
    exits = [r for r in scored if r["expect"] != "continue"]
    return {
        "cases": len(rows),
        "setup_failed": [r["id"] for r in rows if r["passed"] is None],
        "continue": {"passed": sum(r["passed"] for r in continues), "total": len(continues)},
        "exit": {
            "passed": sum(
                r["outcome"] == "exit" and r["intent"] == r["expected_intent"] for r in exits
            ),
            "total": len(exits),
        },
        "false_exits": [r["id"] for r in continues if r["outcome"] == "exit"],
        "missed_exits": [
            r["id"] for r in exits if r["outcome"] != "exit" or r["intent"] != r["expected_intent"]
        ],
        "resume": {r["id"]: r["resumed"] for r in exits if "resumed" in r},
        "failed": [r["id"] for r in scored if not r["passed"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", required=True, choices=["dev", "check"])
    parser.add_argument("--name", required=True)
    parser.add_argument("--allow-hosted", action="store_true")
    args = parser.parse_args()
    cases, digest = load_cases(args.split)
    client, metadata = model_endpoint(parser, args.allow_hosted)
    settings = load_tenant_config("wix")
    if settings.ticket_mode != "hybrid":
        parser.error("The ticket switch evaluation requires Wix hybrid mode")
    metadata.update(prompt_metadata(settings.prompts.router), split=args.split, sha256=digest)
    out = ROOT / "reports" / f"ticket-switch-{args.name}"
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    with (
        psycopg.connect(database_url(), autocommit=True) as db,
        private_append(out / "results.jsonl") as stream,
    ):
        for case in cases:
            store = DraftStore(get_rate_store())
            try:
                row = run_case(case, client, db, store, settings)
            finally:
                store.cleanup()
            rows.append(row)
            private_write(stream, row)
            print(row["id"], row["outcome"], row.get("intent"), row["passed"], flush=True)
    summary = {**metadata, **summarize(rows)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
