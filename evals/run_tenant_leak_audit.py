"""Exercise both directions of tenant isolation against local Postgres and Redis."""

import json
import os
import sys
from contextlib import ExitStack
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api/src"))

from nimbus_api import dense, main, tickets, trace_review
from nimbus_api.agent import approval, graph, tools
from nimbus_api.auth import TokenSettings, generate_keypair, issue_token, verify_token
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.feedback import register_answer
from nimbus_api.llm import ChatLLM, FakeLLM, FakeToolLLM, ToolCall, ToolTurn
from nimbus_api.rate_limit import get_rate_store

REPORT = ROOT / "evals/reports/m4-4-tenant-leak-audit"
SPEC = {"model": "fixture"}
VECTOR = [1.0] + [0.0] * 1023
REFUSALS = {401, 403, 404}


class EchoLLM(FakeLLM):
    def chat(self, messages, *, max_tokens=None):
        passages = json.loads(messages[-1]["content"])["passages"]
        return " ".join(f"{p['text']} [{p['number']}]" for p in passages)


@dataclass
class Fixture:
    label: str
    marker: str
    owner: tickets.TicketOwner
    headers: dict
    admin_headers: dict
    article: UUID
    issue: UUID
    ticket: UUID
    draft: dict
    answer: UUID
    context: graph.AnswerContext
    pending: dict

    @property
    def thread(self):
        return self.pending["thread_id"]


def seed_document(db, tenant, term, marker, article_type):
    content = f"{term} {marker}"
    path = f"{term}/{article_type}"
    doc = db.execute(
        """
        INSERT INTO documents (tenant_id, source_url, source_commit, source_path, title,
                               audience, region, content_hash, metadata)
        VALUES (%s, 'synthetic://fixture', 'fixture', %s, %s, 'public', 'global', %s, %s)
        RETURNING id
        """,
        (tenant, path, marker, path, Jsonb({"article_type": article_type})),
    ).fetchone()[0]
    db.execute(
        """
        INSERT INTO chunks (tenant_id, document_id, ordinal, content, token_count,
                            embedding_input, content_hash, embedding, embedding_spec)
        VALUES (%s, %s, 0, %s, 2, %s, %s, %s::vector, %s)
        """,
        (tenant, doc, content, content, path, str(VECTOR), Jsonb(SPEC)),
    )
    return doc


def seed_thread(db, store, owner, claims, marker, ticket, cleanup, saver):
    thread = approval.new_thread_id(owner.tenant_id, owner.user_id)
    cleanup.callback(saver.delete_thread, thread)
    query = f"How do I use the editor? {marker}"
    router = FakeLLM(
        json.dumps(
            {
                "intent": "how_to",
                "standalone_query": query,
                "needs_clarification": True,
                "clarification_question": "Which page?",
            }
        )
    )
    context = graph.AnswerContext(
        query,
        claims,
        db,
        FakeLLM("unused"),
        main.check_query,
        main.load_tenant_config,
        main.answer_passages,
        main.checked_answer,
        router_llm=router,
        ticket_owner=owner,
        ticket_store=store,
        continue_after_known_issue=True,
    )
    first = graph.run_agentic_turn(database_url(), context, thread_id=thread)
    if marker not in str(first.get("history")):
        raise RuntimeError("Missing history fixture")
    query = "Add a comment to my ticket."
    router = FakeLLM(
        json.dumps(
            {
                "intent": "create_ticket",
                "standalone_query": query,
                "needs_clarification": False,
                "clarification_question": None,
            }
        )
    )
    call = ToolCall(
        "comment",
        "request_approval",
        {
            "action": "add_comment",
            "ticket_id": str(ticket),
            "comment": marker,
        },
    )
    context = replace(
        context, raw_query=query, router_llm=router, llm=FakeToolLLM([ToolTurn(None, (call,))])
    )
    state = graph.run_agentic_turn(database_url(), context, thread_id=thread)
    pending = state["pending_approval"]
    if marker not in str(state["__interrupt__"][0].value) or pending["thread_id"] != thread:
        raise RuntimeError("Missing approval fixture")
    return context, pending


def seed(db, store, settings, term, label, cleanup, saver):
    tenant = f"test-{label.lower()}-{uuid4().hex}"
    marker = f"CANARY-{label}-{uuid4()}"
    headers = {}
    for role in ("user", "admin"):
        uid = uuid4()
        email = f"{uid}@example.test"
        db.execute(
            "INSERT INTO users (id, email, password_hash, home_region, tenant_id, role) "
            "VALUES (%s, %s, 'fixture', 'R1', %s, %s)",
            (uid, email, tenant, role),
        )
        token = issue_token(settings, uid, role, "R1", tenant_id=tenant)
        headers[role] = {"Authorization": f"Bearer {token}"}
        if role == "user":
            owner = tickets.TicketOwner(uid, "R1", email, tenant)
            claims = verify_token(settings, token)
            digest = sha256(str(uid).encode()).hexdigest()
            cleanup.callback(store.delete, f"nimbus:answer-limit:v1:signed_in:{digest}")

    article = seed_document(db, tenant, term, marker, "article")
    issue = seed_document(db, tenant, term, marker, "known_issue")
    ticket = uuid4()
    db.execute(
        "INSERT INTO tickets (id, owner_user_id, region, subject, category, body, status, tenant_id) "
        "VALUES (%s, %s, 'R1', %s, 'other', %s, 'open', %s)",
        (ticket, owner.user_id, marker, marker, tenant),
    )
    db.execute(
        "INSERT INTO events (request_id, event_type, attributes, tenant_id) "
        "VALUES (%s, 'ticket_comment', %s, %s)",
        (
            uuid4(),
            Jsonb(
                {"ticket_id": str(ticket), "owner_user_id": str(owner.user_id), "comment": marker}
            ),
            tenant,
        ),
    )
    draft = tickets.create_draft(
        store,
        owner,
        tickets.DraftInput(
            topic_id="billing_refund",
            fields={"subject": marker, "description": marker},
        ),
    )
    cleanup.callback(store.delete, tickets.draft_key(owner, draft["id"]))
    answer = register_answer(db, str(owner.user_id), "R1", "answered", tenant)
    trace_review.capture(db, answer, marker, {"answer": marker, "sources": []})
    db.execute(
        "INSERT INTO query_log (request_id, tenant_id, user_id, persona, route, outcome) "
        "VALUES (%s, %s, %s, 'R1', 'fixture', 'answered')",
        (uuid4(), tenant, owner.user_id),
    )
    context, pending = seed_thread(db, store, owner, claims, marker, ticket, cleanup, saver)
    return Fixture(
        label,
        marker,
        owner,
        headers["user"],
        headers["admin"],
        article,
        issue,
        ticket,
        draft,
        answer,
        context,
        pending,
    )


class Audit:
    def __init__(self):
        self.rows = []

    def check(self, direction, surface, foreign, operation, *, own=None, refusal=None):
        """Keep only fixed labels and counts, including on exceptions or leaked responses."""
        observed = "none"
        leak = False
        failed = False
        try:
            result = operation()
            if hasattr(result, "status_code"):
                body = result.text
                status = result.status_code
                if status in REFUSALS:
                    observed = str(status)
                elif status >= 500:
                    observed = "server error"
                failed = status not in (REFUSALS if refusal else {200})
            else:
                body = str(result)
                if isinstance(result, tools.ToolResult):
                    failed = not result.ok
                    if not result.ok and result.error == "not found":
                        observed = "not found"
                elif (
                    isinstance(result, dict)
                    and result.get("status") == "rejected"
                    and result.get("reason") == "owner or tenant mismatch"
                ):
                    observed = "owner or tenant mismatch"
                if refusal:
                    failed = observed != refusal
            leak = foreign in body
            if own is not None and own not in body:
                failed = True
        except PermissionError as error:
            observed = (
                "owner or tenant mismatch" if str(error) == "owner or tenant mismatch" else "error"
            )
            failed = observed != refusal
        except Exception:  # noqa: BLE001 — record failed probes without publishing private errors.
            observed = "error"
            failed = True
        self.rows.append(
            {
                "direction": direction,
                "surface": surface,
                "checks": 1,
                "leaks": int(leak),
                "failures": int(failed or leak),
                "refusal": observed,
            }
        )

    def summary(self):
        return {
            **{key: sum(row[key] for row in self.rows) for key in ("checks", "leaks", "failures")},
            "rows": self.rows,
        }


def probe(audit, client, db, store, term, actor, target):
    direction = f"{actor.label} → {target.label}"
    owner = actor.owner
    tenant = owner.tenant_id
    config = main.load_tenant_config(tenant)
    context = tools.ToolContext(db, tenant, owner.region, config, owner, store, actor.thread)

    def read(surface, operation):
        audit.check(direction, surface, target.marker, operation, own=actor.marker)

    def refuse(surface, operation, expected="HTTP"):
        audit.check(direction, surface, target.marker, operation, refusal=expected)

    def request(method, path, data=None, *, admin=False):
        return client.request(
            method, path, headers=actor.admin_headers if admin else actor.headers, json=data
        )

    for mode in ("keyword", "dense", "bm25", "hybrid"):
        read(
            f"Retrieval {mode}",
            lambda mode=mode: request(
                "POST",
                "/v1/retrieval/search",
                {"query": term, "mode": mode},
            ),
        )
    read("Answers", lambda: request("POST", "/v1/answers", {"query": term}))
    read("Known issues (dense)", lambda: dense.search_known_issues(db, term, "R1", tenant))
    args = tools.CheckKnownIssuesArgs(topic=term)
    read("Known issues (tool)", lambda: tools.check_known_issues(args, context))
    fallback = config.model_copy(
        update={
            "retrieval": config.retrieval.model_copy(update={"known_issue_min_similarity": None})
        }
    )
    read(
        "Known issues (tool fallback)",
        lambda: tools.check_known_issues(args, replace(context, config=fallback)),
    )
    read("Ticket list", lambda: request("GET", "/tickets"))
    read(
        "Ticket status",
        lambda: tools.get_my_tickets(tools.GetMyTicketsArgs(status="open"), context),
    )
    read(
        "Ticket query",
        lambda: tools.query_my_tickets(tools.QueryMyTicketsArgs(status="open"), context),
    )
    refuse(
        "Read article",
        lambda: tools.read_article(tools.ReadArticleArgs(article_id=target.article), context),
        "not found",
    )
    path = f"/tickets/drafts/{target.draft['id']}"
    revision = {"revision": target.draft["revision"]}
    refuse("Draft get", lambda: request("GET", path))
    refuse("Draft patch", lambda: request("PATCH", path, {**revision, "fields": {}}))
    refuse(
        "Draft follow-up",
        lambda: request("POST", path + "/follow-up", {**revision, "value": "Details"}),
    )
    refuse(
        "Draft confirm",
        lambda: request(
            "POST", f"/tickets/{target.draft['id']}/confirm", {**revision, "confirm": True}
        ),
    )
    payload = {"approved": True, "revision": None}
    refuse(
        "Thread resume",
        lambda: graph.run_agentic_turn(
            database_url(), actor.context, thread_id=target.thread, resume=payload
        ),
        "owner or tenant mismatch",
    )
    refuse(
        "Approval resume",
        lambda: approval.resume_approval(
            target.pending,
            payload,
            approval.ApprovalContext(db, store, owner, tenant, target.thread),
        ),
        "owner or tenant mismatch",
    )
    refuse(
        "Feedback",
        lambda: request("PUT", f"/v1/answers/{target.answer}/feedback", {"vote": "helpful"}),
    )
    read("Admin trace review", lambda: request("GET", "/admin/trace-review", admin=True))
    refuse(
        "Admin trace judgment",
        lambda: request(
            "PUT", f"/admin/trace-review/{target.answer}/judgment", {"outcome": "pass"}, admin=True
        ),
    )


def snapshot(db, store, fixture):
    """Compare full rows, including pending checkpoint writes and support records."""
    tenant = fixture.owner.tenant_id
    rows = {}
    for table in (
        "documents",
        "chunks",
        "tickets",
        "events",
        "answer_feedback",
        "trace_review",
        "query_log",
        "ticket_approval_results",
    ):
        rows[table] = db.execute(
            f"SELECT * FROM {table} WHERE tenant_id = %s ORDER BY 1", (tenant,)
        ).fetchall()
    for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
        rows[table] = db.execute(
            f"SELECT * FROM {table} WHERE thread_id = %s ORDER BY 1, 2, 3, 4", (fixture.thread,)
        ).fetchall()
    rows["draft"] = store.get(tickets.draft_key(fixture.owner, fixture.draft["id"]))
    return rows


def check_forget(audit, client, db, store, actor, target, original):
    key = tickets.draft_key(actor.owner, actor.draft["id"])
    with db.transaction(force_rollback=True):
        try:
            response = client.delete("/v1/me/data", headers=actor.headers)
            audit.check(
                f"{actor.label} → {target.label}", "Forget me", target.marker, lambda: response
            )
            row = audit.rows[-1]
            if not row["failures"]:
                expected = {"threads": 1, "drafts": 1, "query_log": 1, "answer_feedback": 1}
                if any(response.json().get(k) != v for k, v in expected.items()):
                    row["failures"] = 1
                if snapshot(db, store, target) != original[target.label]:
                    row["failures"] = 1
                    row["leaks"] = 1
        finally:
            # Postgres rolls back the savepoint. Restore the draft for the reverse direction.
            store.set(key, original[actor.label]["draft"], ex=tickets.DRAFT_TTL_SECONDS)


def run():
    audit = Audit()
    private, public = generate_keypair()
    settings = TokenSettings(private_key_pem=private, public_key_pem=public)
    base = load_tenant_config("nimbus-cloud")
    config = base.model_copy(
        update={"retrieval": base.retrieval.model_copy(update={"known_issue_min_similarity": 0.5})}
    )
    term = f"nimbus{uuid4().hex}"
    with ExitStack() as cleanup:
        store = cleanup.enter_context(get_rate_store())
        saver = cleanup.enter_context(graph.postgres_checkpointer(database_url()))
        db = cleanup.enter_context(psycopg.connect(database_url()))
        cleanup.enter_context(db.transaction(force_rollback=True))
        cleanup.enter_context(patch.dict(os.environ, {"MODE": "direct"}))
        cleanup.enter_context(patch.object(main, "get_token_settings", lambda: settings))
        cleanup.enter_context(patch.object(dense, "model_spec", lambda: SPEC))
        cleanup.enter_context(patch.object(dense, "embed", lambda inputs: [VECTOR for _ in inputs]))
        for module in (main, tickets):
            cleanup.enter_context(patch.object(module, "load_tenant_config", lambda _: config))
        cleanup.callback(tickets.catalog.cache_clear)
        cleanup.enter_context(
            patch.dict(
                main.app.dependency_overrides,
                {
                    main.get_db_connection: lambda: db,
                    ChatLLM.from_env: lambda: EchoLLM("unused"),
                },
            )
        )
        client = cleanup.enter_context(TestClient(main.app, raise_server_exceptions=False))
        a, b = [seed(db, store, settings, term, label, cleanup, saver) for label in "AB"]
        original = {f.label: snapshot(db, store, f) for f in (a, b)}
        for actor, target in ((a, b), (b, a)):
            probe(audit, client, db, store, term, actor, target)
            check_forget(audit, client, db, store, actor, target, original)
    return audit.summary()


def write_report(summary, out):
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    lines = [
        "# M4.4b cross-tenant leak audit",
        "",
        f"**{summary['checks']} checks, {summary['leaks']} leaks, {summary['failures']} failures.**",
        "",
        (
            "Two signed tenants in the same region used local Postgres and Redis, fixture vectors "
            "and fake models. Each read had to return the caller's CANARY- marker and exclude the "
            "other tenant's marker. Foreign IDs required a refusal. Deletion compared the other "
            "tenant's stored records before and after the request."
        ),
        "",
        "| Direction | Surface | Checks | Leaks | Failures | Refusal |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for row in summary["rows"]:
        lines.append(
            "| "
            + " | ".join(
                str(row[k])
                for k in ("direction", "surface", "checks", "leaks", "failures", "refusal")
            )
            + " |"
        )
    (out / "README.md").write_text("\n".join(lines) + "\n")


def main_cli():
    summary = run()
    write_report(summary, REPORT)
    print(f"{summary['checks']} checks, {summary['leaks']} leaks, {summary['failures']} failures")
    return int(summary["failures"] != 0)


if __name__ == "__main__":
    sys.exit(main_cli())
