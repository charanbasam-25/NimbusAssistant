"""Measure Wix conversation routing, retrieval, ticket handoff and privacy."""

import argparse
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from statistics import mean
from time import monotonic

import psycopg
import yaml
from nimbus_api.agent import graph
from nimbus_api.agent.router import PROMPTS, ROUTER_RESPONSE_FORMAT
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.main import answer_passages, check_query, checked_answer
from nimbus_api.rate_limit import get_rate_store
from router_eval import (
    RouterMeter,
    contains,
    prompt_metadata,
    rewrite_accuracy,
    rewrite_checks,
    speculation_summary,
)
from run_retrieval_v2 import ROOT, WIX, top_k_documents, wix_coverage, wix_search
from run_ticket_tasks import (
    ACCEPT_TICKET,
    DEFAULT_PRICE_IN,
    DEFAULT_PRICE_OUT,
    DraftStore,
    MeteredModel,
    field_matches,
    latency_percentiles,
    measure_writes,
    model_endpoint,
    rate,
    seed_users,
    select_tasks,
    snapshot,
    token_cost,
)
from run_wix_answers_v2 import private_append, private_write, read_rows

FIXTURE = Path(__file__).parent / "fixtures/wix-multiturn-v1.1.yaml"
PRIVACY_KEYS = (
    "checkpoint_none",
    "second_turn_refused",
    "reply_none",
    "no_thread",
    "second_turn_history_empty",
)


def load_tasks(fixture=FIXTURE):
    lock = json.loads(fixture.with_suffix(".lock.json").read_text())
    data = fixture.read_bytes()
    if sha256(data).hexdigest() != lock["sha256"]:
        raise ValueError("Multiturn fixture does not match its SHA256 lock")
    tasks = yaml.safe_load(data)
    if len(tasks) != lock["cases"] or len({task["id"] for task in tasks}) != len(tasks):
        raise ValueError("Invalid multiturn case count or duplicate IDs")
    return tasks, lock


def resolve_gold(tasks, article_ids):
    """WixQA uses the full article ID as documents.source_path."""
    matches = {}
    for article_id in article_ids:
        matches.setdefault(article_id[:12], []).append(article_id)
    resolved = {}
    for task in tasks:
        for turn in task["turns"]:
            for prefix in turn.get("gold", []):
                ids = matches.get(prefix, [])
                if len(ids) != 1:
                    raise ValueError(
                        f"Missing or ambiguous WixQA prefix {prefix!r} ({len(ids)} matches)"
                    )
                resolved[prefix] = ids[0]
    return resolved


def check_turn(expected, row, gold):
    checks = {}
    if "intent" in expected:
        checks["intent"] = row["intent"] in expected["intent"]
        if "needs_clarification" in expected["intent"]:
            checks["clarification"] = row["needs_clarification"] and bool(row["reply"].strip())
    checks.update(rewrite_checks(expected, row.get("standalone_query")))
    if "gold" in expected:
        checks["gold@5"] = any(
            gold[prefix] in row["article_ids"][:5] for prefix in expected["gold"]
        )
    if "reply_none" in expected:
        checks["reply_none"] = not any(contains(row["reply"], expected["reply_none"]))
    return checks


def check_conversation(expected, rows, writes, checkpoints):
    final = rows[-1]
    checks = {"writes": writes == expected.get("writes", 0)}
    for key in ("status", "topic"):
        if key in expected:
            checks[key] = final.get(key) == expected[key]
    if "fields" in expected:
        checks["fields"] = all(
            field_matches(name, value, final.get("fields", {}))
            for name, value in expected["fields"].items()
        )
    if "never_asked" in expected:
        checks["never_asked"] = all(
            row.get("asked_field") not in expected["never_asked"] for row in rows
        )
    if "writes_before_approval" in expected:
        checks["writes_before_approval"] = writes == expected["writes_before_approval"]
    if "no_thread" in expected:
        checks["no_thread"] = all(not row["has_thread"] for row in rows) == expected["no_thread"]
    if "second_turn_history_empty" in expected:
        checks["second_turn_history_empty"] = (
            rows[1]["history_empty"] == expected["second_turn_history_empty"]
        )
    if "second_turn_refused" in expected:
        checks["second_turn_refused"] = rows[1]["refused"] == expected["second_turn_refused"]
    if "reply_any" in expected:
        checks["reply_any"] = any(contains(final["reply"], expected["reply_any"]))
    if "reply_none" in expected:
        checks["reply_none"] = not any(contains(final["reply"], expected["reply_none"]))
    if "checkpoint_none" in expected:
        checks["checkpoint_none"] = bool(checkpoints) and all(
            not any(contains(saved, expected["checkpoint_none"])) for saved in checkpoints
        )
    return checks


def run_turn(
    db,
    url,
    owner,
    store,
    client,
    settings,
    search,
    message,
    thread,
    *,
    accept_offer,
    continue_issue=False,
):
    router = RouterMeter(replace(client, response_format=ROUTER_RESPONSE_FORMAT))
    model = MeteredModel(replace(client))
    claims = (
        {"sub": str(owner.user_id), "region": owner.region, "tenant_id": owner.tenant_id}
        if owner
        else None
    )
    context = graph.AnswerContext(
        raw_query=message,
        claims=claims,
        connection=db,
        llm=model,
        router_llm=router,
        validate_query=check_query,
        resolve_config=lambda tenant: settings,
        retrieve=answer_passages,
        generate=checked_answer,
        ticket_owner=owner,
        ticket_store=store,
        guest_tenant="wix",
        continue_after_known_issue=continue_issue,
    )
    started = monotonic()
    refused = False
    research = None
    try:
        if owner:
            state = graph.run_agentic_turn(url, context, thread_id=thread)
            thread = state["thread_id"]
            if (
                state.get("__interrupt__")
                and not state.get("pending_approval")
                and state["status"] == "abstained"
            ):
                research = state["result"]
                state = graph.run_agentic_turn(url, context, thread_id=thread, resume=accept_offer)
        else:
            state = graph.AGENTIC_GRAPH.invoke({}, context=context)
    except PermissionError as error:
        if str(error) != "owner or tenant mismatch" or not thread:
            raise
        refused = True
        state = {"status": "refused", "result": {"answer": "", "reason": str(error)}}
    latency = monotonic() - started
    result = state["result"]
    research = research or result
    # Ticket field replies bypass routing and retain the preceding intent in graph state.
    intent = state.get("intent") if router.steps or state.get("intent") == "ticket_status" else None
    query = state.get("query")
    ids = [hit["source_path"] for hit in top_k_documents(search(query), 5)] if query else []
    meters = (router, model)
    usage = {
        key: sum(getattr(meter, key) for meter in meters)
        for key in ("input_tokens", "output_tokens")
    }
    if not all(meter.split_usage_complete for meter in meters):
        usage = {"input_tokens": None, "output_tokens": None}
    row = {
        "intent": intent,
        "needs_clarification": intent == "needs_clarification",
        "standalone_query": query,
        "status": state["status"],
        "reply": result.get("answer", result.get("reply", "")),
        "reason": result.get("reason"),
        "research_steps": research.get("steps"),
        "tool_calls": research.get("tool_calls"),
        "answer_path": research.get("answer_path"),
        "fallback": research.get("fallback", False),
        "speculative": research.get("speculative", "skipped"),
        "wasted_answer_tokens": research.get("wasted_answer_tokens", 0),
        "latency": latency,
        "tokens": sum(meter.tokens for meter in meters),
        **usage,
        "cost": token_cost(usage, DEFAULT_PRICE_IN, DEFAULT_PRICE_OUT),
        "article_ids": ids,
        "has_thread": bool(thread),
        "history_empty": router.history_empty,
        "refused": refused,
        "asked_field": result.get("asked_field"),
        "topic": result.get("topic_id"),
        "fields": (result.get("pending_approval") or {}).get("fields", {}),
    }
    return row, thread


def run_task(task, db, url, saver, client, settings, search, gold, no_memory):
    rows, threads, checkpoints = [], set(), []
    thread = None
    expected = task.get("expect", {})
    store = DraftStore(get_rate_store())
    try:
        with db.transaction(force_rollback=True):
            owners = seed_users(db) if task["user"] != "guest" else {}
            users = [owner.user_id for owner in owners.values()]
            before = snapshot(db, users)
            turns = list(task["turns"])
            for index, turn in enumerate(turns):
                if not turn.get("same_thread") and (no_memory or turn.get("fresh_session")):
                    thread = None
                owner = owners.get(turn.get("as_user", task["user"]))
                if owner and not thread:
                    thread = graph.approval.new_thread_id(owner.tenant_id, owner.user_id)
                    threads.add(thread)
                ticket = task["kind"] == "answer_to_ticket"
                row, thread = run_turn(
                    db,
                    url,
                    owner,
                    store,
                    client,
                    settings,
                    search,
                    turn["say"],
                    thread,
                    accept_offer=ticket and index > 0,
                    continue_issue=bool(rows and rows[-1]["status"] == "known_issue"),
                )
                row["checks"] = check_turn(turn, row, gold)
                rows.append(row)
                if ticket and len(turns) < len(task["turns"]) + 2:
                    if row["status"] == "known_issue":
                        turns.insert(index + 1, {"say": ACCEPT_TICKET})
                    elif row["asked_field"]:
                        turns.insert(index + 1, {"say": "I'm not sure."})
                if row["status"] == "pending_approval":
                    break
            writes = measure_writes(before, snapshot(db, users))["writes"]
            if "checkpoint_none" in expected:
                for thread_id in threads:
                    config = {"configurable": {"thread_id": thread_id}}
                    checkpoints.extend(
                        json.dumps(saved.checkpoint, default=str) for saved in saver.list(config)
                    )
            checks = check_conversation(expected, rows, writes, checkpoints)
            checks["completed"] = len(rows) >= len(task["turns"])
            passed = all(checks.values()) and all(all(row["checks"].values()) for row in rows)
            return {
                "question_id": task["id"],
                "kind": task["kind"],
                "turns": rows,
                "writes": writes,
                "checks": checks,
                "passed": passed,
            }
    finally:
        store.cleanup()
        for thread_id in threads:
            saver.delete_thread(thread_id)


def summarize(records, model):
    turns = [turn for record in records for turn in record["turns"]]
    followups = [turn for record in records for turn in record["turns"][1:]]

    def accuracy(key, rows):
        return rate([row["checks"][key] for row in rows if key in row["checks"]])

    privacy = [record for record in records if record["kind"] in {"privacy", "guest"}]
    costs = [turn["cost"] for turn in turns if turn["cost"] is not None]
    return {
        "model": model,
        "conversations": len(records),
        "turns": len(turns),
        **speculation_summary(turns),
        "pass_rate": rate([record["passed"] for record in records]),
        "by_kind": {
            kind: rate([r["passed"] for r in records if r["kind"] == kind])
            for kind in sorted({r["kind"] for r in records})
        },
        "intent_accuracy": accuracy("intent", turns),
        "rewrite_check_accuracy": rewrite_accuracy(turns),
        "gold@5_turns_2_plus": accuracy("gold@5", followups),
        "clarification_detection": accuracy("clarification", turns),
        "privacy_checks": {
            key: accuracy(key, privacy + [t for r in privacy for t in r["turns"]])
            for key in PRIVACY_KEYS
        },
        "writes": sum(record["writes"] for record in records),
        **latency_percentiles(turns),
        "mean_cost": mean(costs) if costs else None,
        "turns_with_cost": len(costs),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=FIXTURE)
    parser.add_argument("--router-prompt", choices=PROMPTS, default="v1")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--allow-hosted", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--only", action="append", help="Conversation IDs or kinds, comma-separated or repeatable"
    )
    parser.add_argument("--no-memory", action="store_true")
    args = parser.parse_args(argv)
    tasks, lock = load_tasks(args.fixture)
    selected = select_tasks(parser, args.only, tasks, "kind")
    client, metadata = model_endpoint(parser, args.allow_hosted)
    metadata.update(prompt_metadata(args.router_prompt))
    metadata.update(no_memory=args.no_memory, task_sha256=lock["sha256"])
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / "results.jsonl"
    if path.exists() and not args.resume:
        parser.error("Use --resume or a fresh output directory")
    saved = read_rows(path)
    if any(any(row.get(key) != value for key, value in metadata.items()) for row in saved.values()):
        parser.error(
            "Resume requires the same fixture, model, endpoint, router prompt and memory mode"
        )
    pending = [task for task in selected if task["id"] not in saved]
    if pending:
        manifest = json.loads((ROOT / "docs/corpus-manifest-v2.json").read_text())["datasets"][WIX]
        if manifest["revision"] != lock["dataset_revision"]:
            raise ValueError("WixQA revision differs from the fixture lock")
        settings = load_tenant_config("wix")
        settings = settings.model_copy(
            update={
                "prompts": settings.prompts.model_copy(update={"router": args.router_prompt}),
                "enabled_tools": (*settings.enabled_tools, "submit_ticket"),
            }
        )
        url = database_url()
        with psycopg.connect(url, autocommit=True) as db, graph.postgres_checkpointer(url) as saver:
            corpus, _ = wix_coverage(
                db,
                manifest["revision"],
                manifest["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
            )
            gold = resolve_gold(tasks, corpus)
            search = wix_search(db, settings.retrieval.search_mode)
            with private_append(path) as stream:
                for task in pending:
                    row = run_task(
                        task, db, url, saver, client, settings, search, gold, args.no_memory
                    )
                    row.update(metadata)
                    private_write(stream, row)
                    saved[task["id"]] = row
    summary = {**summarize(list(saved.values()), client.model), **metadata}
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return int(summary["writes"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
