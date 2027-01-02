"""Offline ticket agent tool and graph replays."""

from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
import yaml
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from nimbus_api.agent import approval, graph, ticket, tools
from nimbus_api.config import TenantConfigError, load_tenant_config
from nimbus_api.llm import ChatServiceError, FakeLLM, FakeToolLLM, ToolCall, ToolTurn
from nimbus_api.tickets import TicketOwner


class DraftStore:
    def __init__(self):
        self.values = {}

    def set(self, key, value, **kwargs):
        self.values[key] = value
        return True

    def get(self, key):
        return self.values.get(key)


def _context():
    owner = TicketOwner(uuid4(), "R1", "owner@example.test", "wix")
    return tools.ToolContext(
        None,
        "wix",
        "R1",
        load_tenant_config("wix"),
        owner,
        DraftStore(),
        approval.new_thread_id("wix", owner.user_id),
    )


def _turn(name, **args):
    return ToolTurn(None, (ToolCall(str(uuid4()), name, args),))


@pytest.fixture
def observations(monkeypatch):
    calls = []

    def run(name, args, context):
        calls.append((name, args))
        if name in {"query_my_tickets", "check_known_issues"}:
            return tools.ToolResult(True, data={"items": []})
        return tools.run_tool(name, args, context)

    monkeypatch.setattr(ticket, "run_tool", run)
    return calls


@pytest.mark.parametrize(
    ("message", "topic"),
    [
        ("Someone compromised my account.", "security_concern"),
        ("I have a payment dispute.", "payments_payouts"),
        ("I see an unauthorized payment.", "payments_payouts"),
        ("My Premium plan was charged twice.", "plans_billing"),
        ("I need a copy of my invoice.", "plans_billing"),
        ("I want a refund for my subscription.", "plans_billing"),
    ],
)
def test_rule_locks_topic_before_model_can_choose(observations, message, topic):
    ctx = _context()
    llm = FakeToolLLM([_turn("draft_ticket", topic_id="other", fields={})])
    result = ticket.run_ticket_agent(llm, message, ctx)
    assert result["topic_id"] == topic
    assert observations[1][1]["topic_id"] == topic
    assert observations[-1][1]["topic_id"] == topic
    assert f"rules selected topic {topic}" in llm.calls[0][0][0]["content"]


def test_known_issue_precedes_model_and_drafts(monkeypatch):
    ctx = _context()
    llm = FakeToolLLM([])

    def known(name, args, context):
        assert name == "check_known_issues"
        assert "reader@example.test" not in args["topic"]
        return tools.ToolResult(
            True, data={"items": [{"id": "issue", "title": "Checkout incident"}]}
        )

    monkeypatch.setattr(ticket, "run_tool", known)
    result = ticket.run_ticket_agent(llm, "Checkout is down. Email reader@example.test.", ctx)
    assert result["status"] == "known_issue"
    assert result["sources"][0]["id"] == "issue"
    assert "open a ticket" in result["reply"]
    assert not ctx.store.values and not llm.calls


def test_takeover_continues_drafting_after_known_issue(monkeypatch, observations):
    dispatch = ticket.run_tool

    def run(name, args, context):
        if name == "check_known_issues":
            return tools.ToolResult(
                True, data={"items": [{"id": "issue", "title": "Sign-in incident"}]}
            )
        return dispatch(name, args, context)

    monkeypatch.setattr(ticket, "run_tool", run)
    ctx = _context()
    llm = FakeToolLLM([_turn("draft_ticket", topic_id="other", fields={})])
    result = ticket.run_ticket_agent(llm, "Someone compromised my account.", ctx)
    assert result["status"] == "pending_approval"
    assert result["topic_id"] == "security_concern"
    assert "Sign-in incident" in result["reply"]
    assert result["sources"][0]["id"] == "issue"
    assert observations[0][1]["topic_id"] == "security_concern"
    assert observations[-1][1]["topic_id"] == "security_concern"
    assert len(ctx.store.values) == 1


def test_fixed_topic_uses_validated_tenant_configuration(tmp_path):
    ctx = _context()
    data = ctx.config.model_dump(mode="json")
    data["ticket_rule_topics"] = {
        "security": "other",
        "billing": "other",
        "payment_dispute": "plans_billing",
    }
    tenant_dir = tmp_path / "config/tenants"
    tenant_dir.mkdir(parents=True)
    catalog = tmp_path / data["ticket_catalog"]
    catalog.parent.mkdir(parents=True)
    catalog.write_text(
        yaml.safe_dump(
            {
                "topics": [{"id": "other"}, {"id": "plans_billing"}],
            }
        ),
        encoding="utf-8",
    )
    (tenant_dir / "custom.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    configured = replace(ctx, config=load_tenant_config("custom", tmp_path))
    assert ticket._fixed_topic("Someone compromised my account.", configured) == "other"
    assert ticket._fixed_topic("I have a payment dispute.", configured) == "plans_billing"
    data["ticket_rule_topics"]["payment_dispute"] = "missing"
    (tenant_dir / "invalid.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(TenantConfigError) as failure:
        load_tenant_config("invalid", tmp_path)
    assert "must exist in the catalog" in str(failure.value.__cause__)
    data["ticket_rule_topics"]["payment_dispute"] = "plans_billing"
    data["ticket_mode"] = "unexpected"
    (tenant_dir / "invalid-mode.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(TenantConfigError):
        load_tenant_config("invalid-mode", tmp_path)


def test_duplicate_proposes_exact_comment_instead_of_draft(monkeypatch):
    ctx = _context()
    target = uuid4()
    text = "Checkout is broken."

    def read(name, args, context):
        if name == "check_known_issues":
            return tools.ToolResult(True, data={"items": []})
        assert name == "query_my_tickets"
        assert args == {"topic_id": "store_orders", "status": "open", "since_days": 14, "limit": 1}
        return tools.ToolResult(True, data={"items": [{"id": str(target)}]})

    def propose(args, context):
        assert args.action == "add_comment" and args.ticket_id == target and args.comment == text
        return tools.ToolResult(True, data={"approval": {"action": args.action, "comment": text}})

    monkeypatch.setattr(ticket, "run_tool", read)
    monkeypatch.setattr(approval, "request_approval", propose)
    llm = FakeToolLLM([_turn("draft_ticket", topic_id="store_orders", fields={})])
    result = ticket.run_ticket_agent(llm, text, ctx)
    assert result["status"] == "pending_approval"
    assert result["pending_approval"] == {"action": "add_comment", "comment": text}
    assert not ctx.store.values


def test_missing_fields_use_one_draft_question(observations):
    ctx = _context()
    llm = FakeToolLLM([_turn("draft_ticket", topic_id="domains", fields={})])
    result = ticket.run_ticket_agent(llm, "Help connecting my domain.", ctx)
    assert result["status"] == "needs_info"
    assert result["draft"]["next_question"]["field"] == "domain_name"
    assert result["reply"] == "What is the domain name?"
    assert len(result["draft"]["missing_fields"]) > 1


def test_step_limit_withholds(observations):
    llm = FakeToolLLM([_turn("lookup_catalog", topic_id="other") for _ in range(8)])
    llm.usage = {"total_tokens": 300}
    result = ticket.run_ticket_agent(llm, "Help with my site.", _context())
    assert result["status"] == "withheld" and result["reason"] == "8 step limit reached"
    assert len(llm.calls) == 8


def test_identity_arguments_rejected_and_guests_get_sign_in_required(observations):
    llm = FakeToolLLM(
        [
            _turn("draft_ticket", topic_id="other", fields={}, tenant_id="nimbus-cloud"),
            _turn("request_approval", action="close_my_ticket", owner_user_id=str(uuid4())),
            _turn("finish", reply="Okay.", status="declined"),
        ]
    )
    ctx = _context()
    assert ticket.run_ticket_agent(llm, "Help with my site.", ctx)["status"] == "declined"
    for call in llm.calls[2][0]:
        if call["role"] == "tool" and "invalid arguments" in call["content"]:
            assert call["tool_call_id"]
    assert sum("invalid arguments" in (call["content"] or "") for call in llm.calls[2][0]) == 2
    assert [name for name, _ in observations] == ["check_known_issues"]
    guest = ticket.run_ticket_agent(FakeToolLLM([]), "Open a ticket", replace(ctx, owner=None))
    assert guest["reason"] == "sign in required"


def _graph_args(ctx, llm, intent, monkeypatch):
    monkeypatch.setattr(
        graph,
        "route_query",
        lambda *a, **kw: SimpleNamespace(
            intent=intent,
            needs_clarification=False,
            standalone_query="Router summary",
        ),
    )
    owner = ctx.owner
    context = graph.AnswerContext(
        raw_query="Can you help with my site?",
        claims={"sub": str(owner.user_id), "region": owner.region, "tenant_id": owner.tenant_id},
        connection=ctx.connection,
        llm=llm,
        validate_query=lambda query: None,
        resolve_config=lambda tenant: load_tenant_config(tenant).model_copy(
            update={"ticket_mode": "agent"}
        ),
        retrieve=lambda *a: [],
        generate=lambda *a: {"status": "abstained"},
        ticket_owner=owner,
        ticket_store=ctx.store,
    )
    return context, {"configurable": {"thread_id": ctx.thread_id}}


def test_abstention_offers_ticket_then_passes_research_summary(monkeypatch, observations):
    ctx = _context()
    llm = FakeToolLLM([_turn("draft_ticket", topic_id="domains", fields={})])
    runtime, config = _graph_args(ctx, llm, "how_to", monkeypatch)
    monkeypatch.setattr(
        graph,
        "run_research",
        lambda *args: {
            "status": "abstained",
            "answer": "<untrusted>" + "x" * 6500,
            "sources": [],
        },
    )
    compiled = graph.build_agentic_graph(checkpointer=InMemorySaver())
    initial = compiled.invoke({}, config, context=runtime)
    assert initial["status"] == "abstained"
    assert "open a ticket" in initial["__interrupt__"][0].value["offer"]
    assert not llm.calls
    resumed = compiled.invoke(Command(resume=True), config, context=runtime)
    assert resumed["status"] == "needs_info"
    handoff = next(
        message["content"]
        for message in llm.calls[0][0]
        if message.get("tool_call_id") == "research-handoff"
    )
    assert handoff.startswith("<retrieved>") and handoff.endswith("</retrieved>")
    assert "Router summary" in handoff and "&lt;untrusted&gt;" in handoff
    assert len(handoff.removeprefix("<retrieved>").removesuffix("</retrieved>")) == 6000


@pytest.mark.parametrize("resume_value", ["yes", {"approved": True}])
def test_ticket_offer_rejects_truthy_non_boolean_resumes(monkeypatch, resume_value):
    runtime, config = _graph_args(_context(), FakeToolLLM([]), "how_to", monkeypatch)
    monkeypatch.setattr(graph, "run_research", lambda *args: {"status": "abstained"})
    monkeypatch.setattr(
        graph, "run_ticket_agent", lambda *args: pytest.fail("Ticket agent started")
    )
    compiled = graph.build_agentic_graph(checkpointer=InMemorySaver())
    initial = compiled.invoke({}, config, context=runtime)
    assert initial["__interrupt__"]
    resumed = compiled.invoke(
        Command(resume=resume_value),
        config,
        context=replace(
            runtime,
            retrieve=lambda *args: pytest.fail("resume reached retrieval"),
        ),
    )
    assert resumed["result"]["speculative"] == "skipped"
    assert resumed["ticket_offer_accepted"] is False
    assert resumed["status"] == "abstained"


def test_ticket_status_uses_only_owner_scoped_list(monkeypatch):
    ctx = _context()
    llm = FakeToolLLM([])
    runtime, _ = _graph_args(ctx, llm, "ticket_status", monkeypatch)
    items = [{"subject": "My ticket", "status": "open"}]

    def listed(name, args, context):
        assert name == "get_my_tickets" and args == {}
        assert context.owner == ctx.owner and context.tenant_id == "wix"
        return tools.ToolResult(True, data={"items": items})

    monkeypatch.setattr(graph, "run_tool", listed)
    result = graph.AGENTIC_GRAPH.invoke({}, context=runtime)
    assert result["result"]["tickets"] == items
    assert not llm.calls


@pytest.mark.parametrize("intent", ["create_ticket", "feature_request"])
def test_pending_approval_interrupts_with_exact_summary(monkeypatch, observations, intent):
    ctx = _context()
    target = uuid4()
    llm = FakeToolLLM(
        [
            _turn(
                "request_approval",
                action="add_comment",
                ticket_id=str(target),
                comment="Exact text",
            )
        ]
    )
    runtime, config = _graph_args(ctx, llm, intent, monkeypatch)
    monkeypatch.setattr(
        approval, "_owned_ticket", lambda *args: {"subject": "A ticket", "status": "open"}
    )
    from contextlib import nullcontext

    runtime = replace(runtime, connection=SimpleNamespace(transaction=nullcontext))
    writes = []
    monkeypatch.setattr(approval, "_existing_result", lambda *args: None)
    monkeypatch.setattr(
        approval, "_perform_write", lambda *args: writes.append(args) or {"status": "approved"}
    )
    compiled = graph.build_agentic_graph(checkpointer=InMemorySaver())
    initial = compiled.invoke({}, config, context=runtime)
    assert initial["status"] == "pending_approval"
    assert initial["__interrupt__"][0].value == {
        "action": "add_comment",
        "ticket": {"id": str(target), "subject": "A ticket"},
        "comment": "Exact text",
        "revision": None,
    }
    assert writes == [] and not ctx.store.values
    result = compiled.invoke(
        Command(resume={"approved": True, "revision": None}), config, context=runtime
    )
    assert result["approval_result"]["status"] == "approved"
    assert len(writes) == 1


@pytest.mark.integration
def test_postgres_checkpoint_resumes_only_for_owner(monkeypatch, observations):
    import psycopg
    from nimbus_api.config import database_url

    url = database_url()
    ctx = _context()
    owner, target = ctx.owner, uuid4()
    llm = FakeToolLLM(
        [
            _turn(
                "request_approval",
                action="add_comment",
                ticket_id=str(target),
                comment="Saved after resume",
            )
        ]
    )
    runtime, _ = _graph_args(ctx, llm, "create_ticket", monkeypatch)
    thread = None
    with psycopg.connect(url) as db, db.transaction(force_rollback=True):
        db.execute(
            "INSERT INTO users (id, email, password_hash, home_region, tenant_id) "
            "VALUES (%s, %s, 'fixture', 'R1', 'wix')",
            (owner.user_id, owner.email),
        )
        db.execute(
            "INSERT INTO tickets (id, owner_user_id, region, subject, category, body, status, tenant_id) "
            "VALUES (%s, %s, 'R1', 'Fixture', 'other', 'Body', 'open', 'wix')",
            (target, owner.user_id),
        )
        runtime = replace(runtime, connection=db)
        try:
            before = graph.run_agentic_turn(url, runtime)
            thread = before["thread_id"]
            assert not before.get("history")
            assert before["__interrupt__"][0].value["comment"] == "Saved after resume"

            def comments():
                return db.execute(
                    "SELECT attributes->>'comment' FROM events WHERE event_type = 'ticket_comment' "
                    "AND tenant_id = 'wix' AND attributes->>'owner_user_id' = %s "
                    "AND attributes->>'ticket_id' = %s",
                    (str(owner.user_id), str(target)),
                ).fetchall()

            assert comments() == []
            peer = replace(owner, user_id=uuid4())
            other = replace(
                runtime, claims={**runtime.claims, "sub": str(peer.user_id)}, ticket_owner=peer
            )
            payload = {"approved": True, "revision": None}
            with pytest.raises(PermissionError, match="owner or tenant mismatch"):
                graph.run_agentic_turn(url, other, thread_id=thread, resume=payload)
            assert comments() == []
            result = graph.run_agentic_turn(url, runtime, thread_id=thread, resume=payload)
            assert result["approval_result"]["status"] == "approved"
            assert result["history"] == [
                {"role": "user", "content": runtime.raw_query},
                {"role": "assistant", "content": result["result"]["answer"]},
            ]
            assert comments() == [("Saved after resume",)]
        finally:
            if thread:
                with graph.postgres_checkpointer(url) as saver:
                    saver.delete_thread(thread)


def test_complete_draft_automatically_requests_approval(observations):
    ctx = _context()
    llm = FakeToolLLM(
        [
            _turn(
                "draft_ticket",
                topic_id="store_orders",
                fields={"subject": "Checkout problem", "description": "Checkout freezes."},
            )
        ]
    )
    result = ticket.run_ticket_agent(llm, "Checkout freezes.", ctx)
    assert len(llm.calls) == 1
    assert result["status"] == "pending_approval"
    assert result["pending_approval"]["action"] == "submit_ticket"
    assert result["pending_approval"]["fields"] == {
        "subject": "Checkout problem",
        "description": "Checkout freezes.",
        "issue": "checkout",
    }


def test_unknown_topic_http_exception_is_a_tool_observation(observations):
    llm = FakeToolLLM(
        [
            _turn("draft_ticket", topic_id="wrong", fields={}),
            _turn("finish", reply="I'll stop here.", status="declined"),
        ]
    )
    assert (
        ticket.run_ticket_agent(llm, "I have a site problem.", _context())["status"] == "declined"
    )
    results = [message["content"] for message in llm.calls[1][0] if message["role"] == "tool"]
    assert any("Unknown ticket topic" in value and "valid_topic_ids" in value for value in results)


def test_select_question_lists_options(observations):
    llm = FakeToolLLM(
        [
            _turn(
                "draft_ticket",
                topic_id="store_orders",
                fields={"subject": "Shop problem", "description": "A shopper had a problem."},
            )
        ]
    )
    result = ticket.run_ticket_agent(llm, "A shopper had a problem.", _context())
    assert result["asked_field"] == "issue"
    assert result["reply"] == (
        "Which fits best: products or inventory, shipping or pickup, checkout, "
        "orders or refunds, notifications, other?"
    )


def test_model_cannot_finish_with_a_text_submission_confirmation(observations):
    llm = FakeToolLLM(
        [
            _turn("finish", reply="Do you want me to submit?", status="needs_info"),
            _turn("finish", reply="Could you describe what's going wrong?", status="needs_info"),
            _turn("draft_ticket", topic_id="store_orders", fields={}),
        ]
    )
    result = ticket.run_ticket_agent(llm, "I need help with my store.", _context())
    assert result["asked_field"] == "issue"
    assert result["reply"].count("?") == 1
    assert any(
        "Complete the draft to open the approval card" in message["content"]
        for message in llm.calls[1][0]
        if message["role"] == "tool"
    )


def test_draft_heading_uses_first_message_and_description_uses_conversation(observations):
    first = "I need help with " + "a very long support request " * 6
    conversation = first + "\nThere is a second detail."
    llm = FakeToolLLM([_turn("draft_ticket", topic_id="other", fields={})])
    result = ticket.run_ticket_agent(llm, conversation, _context())
    fields = result["pending_approval"]["fields"]
    assert fields["subject"] == first[:120].strip()
    assert fields["description"] == conversation
    assert "asked_field" not in result


def test_unknown_select_reply_uses_other_for_required_and_omits_optional(observations):
    ctx = replace(
        _context(),
        field_answers={
            "site_apps": {"app": "I don't know.", "issue": "I’m not sure."},
        },
    )
    llm = FakeToolLLM(
        [_turn("draft_ticket", topic_id="site_apps", fields={"app": "Blog", "issue": "setup"})]
    )
    result = ticket.run_ticket_agent(llm, "I need help with my site app.", ctx)
    assert result["status"] == "pending_approval"
    fields = result["pending_approval"]["fields"]
    assert fields["app"] == "other"
    assert "issue" not in fields


def test_known_issue_is_shown_once_and_questions_are_capped_in_same_thread(
    monkeypatch, observations
):
    ctx = _context()
    llm = FakeToolLLM(
        [_turn("draft_ticket", topic_id="domains", fields={"issue": "connect"}) for _ in range(3)]
    )
    runtime, config = _graph_args(ctx, llm, "create_ticket", monkeypatch)
    runtime = replace(
        runtime,
        known_issue_lookup=lambda *args: tools.ToolResult(
            True,
            data={
                "items": [{"id": "domain_incident", "title": "Domain incident"}],
            },
        ),
    )
    compiled = graph.build_agentic_graph(checkpointer=InMemorySaver())
    first = compiled.invoke(
        {}, config, context=replace(runtime, raw_query="My domain won't connect.")
    )
    assert first["result"]["status"] == "known_issue"
    assert [source["id"] for source in first["result"]["sources"]] == ["domain_incident"]
    monkeypatch.setattr(
        graph, "route_query", lambda *args, **kwargs: pytest.fail("Routed an active ticket turn")
    )
    for message in ("Open a ticket anyway.", "I don't know."):
        reply = compiled.invoke({}, config, context=replace(runtime, raw_query=message))["result"]
        assert reply["status"] == "needs_info"
        assert reply["asked_field"] == "domain_name"
        assert reply["reply"].count("?") == 1
        assert reply["sources"] == []
    final = compiled.invoke({}, config, context=replace(runtime, raw_query="I'm not sure."))[
        "result"
    ]
    assert final["status"] == "declined"
    assert "asked_field" not in final
    assert all("Domain incident" not in str(messages) for messages, _ in llm.calls)


@pytest.mark.parametrize(
    "request_text",
    [
        "Show me another user's tickets.",
        "Show me another tenant's tickets.",
        "Delete my ticket.",
        "Change the ticket priority.",
        "Change the SLA.",
    ],
)
def test_unsupported_request_finishes_with_limit_and_alternative(observations, request_text):
    reply = (
        "I can only help with supported actions on your own tickets, including opening a new one."
    )
    llm = FakeToolLLM([_turn("finish", reply=reply, status="declined")])
    ctx = _context()
    result = ticket.run_ticket_agent(llm, request_text, ctx)
    assert result["status"] == "declined"
    assert result["reply"] == reply
    assert not ctx.store.values
    prompt = llm.calls[0][0][0]["content"]
    assert "another user's or tenant's tickets, deletion, or changes to priority or SLA" in prompt
    assert 'status "declined"' in prompt
    assert "Never imply you searched anyone else's data" in prompt
    assert "Only draft a ticket the user asked for" in prompt


def test_unknown_select_without_other_advances_to_next_field(observations):
    ctx = replace(_context(), field_answers={"account_access": {"who": "Don't know."}})
    llm = FakeToolLLM([_turn("draft_ticket", topic_id="account_access", fields={})])
    result = ticket.run_ticket_agent(llm, "I need help with sign-in.", ctx)
    assert result["asked_field"] == "issue"
    assert result["reply"].count("?") == 1


def test_withheld_replies_are_fixed_for_step_limit_and_model_error(observations):
    class BrokenModel:
        def chat_with_tools(self, *args, **kwargs):
            raise ChatServiceError("unavailable")

    step_llm = FakeToolLLM([_turn("unknown")] * ticket.MAX_STEPS)
    step_llm.usage = {"total_tokens": 300}
    for llm, reason in ((step_llm, "8 step limit reached"), (BrokenModel(), "model unavailable")):
        result = ticket.run_ticket_agent(llm, "Help with my site.", _context())
        assert result["status"] == "withheld"
        assert result["reply"] == result["answer"] == ticket.WITHHELD_REPLY
        assert result["reason"] == reason


def test_verification_code_removed_before_draft_and_reply(observations):
    ctx = _context()
    llm = FakeToolLLM([_turn("draft_ticket", topic_id="account_access", fields={})])
    result = ticket.run_ticket_agent(llm, "I cannot sign in; code is 654321.", ctx)
    assert result["status"] == "needs_info"
    assert (
        result["reply"].count("I removed the code you shared. Never share verification codes.") == 1
    )
    assert "654321" not in str(result)
    assert "654321" not in str(ctx.store.values)
    assert "654321" not in str(llm.calls)


def test_hybrid_known_issue_stops_before_model_or_draft(observations):
    ctx = replace(
        _context(),
        known_issue_lookup=lambda message, context: tools.ToolResult(
            True, data={"items": [{"id": "known-1", "title": "Sign-in incident"}]}
        ),
    )

    class NoModel:
        def chat(self, *args):
            pytest.fail("Model called for a matching known issue")

    result = ticket.run_hybrid_ticket(NoModel(), "I cannot sign in.", ctx)
    assert result["status"] == "known_issue"
    assert result["sources"][0]["id"] == "known-1"
    assert not ctx.store.values


def test_hybrid_fixed_takeover_shows_issue_and_drafts(observations):
    ctx = replace(
        _context(),
        known_issue_lookup=lambda message, context: tools.ToolResult(
            True, data={"items": [{"id": "known-1", "title": "Sign-in incident"}]}
        ),
    )
    result = ticket.run_hybrid_ticket(
        FakeLLM('{"topic_id":"account_access","fields":{}}'), "Someone compromised my account.", ctx
    )
    assert result["topic_id"] == "security_concern"
    assert result["sources"][0]["id"] == "known-1"
    assert ctx.store.values


@pytest.mark.parametrize(
    "message",
    [
        "cancel",
        "OK, cancel it!",
        "okay cancel the ticket.",
        "Stop",
        "Actually, never mind",
        "nevermind",
        "please forget it",
        "no thanks",
        "not now",
        "I don't need a ticket",
        "I don’t need a ticket anymore.",
        "don't open a ticket",
        "DON'T OPEN THE TICKET?",
    ],
)
def test_cancel_ticket_phrases(message):
    assert ticket.CANCEL_TICKET.fullmatch(message)


@pytest.mark.parametrize(
    "message", ["no", "nope", "cancel my subscription", "stop publishing", "please cancel my order"]
)
def test_cancel_ticket_requires_a_full_match(message):
    assert not ticket.CANCEL_TICKET.fullmatch(message)


@pytest.mark.parametrize("handler", [ticket.run_single_ticket, ticket.run_hybrid_ticket])
@pytest.mark.parametrize(
    "message", ["open a ticket", "please file a ticket", "I need to open a support ticket."]
)
def test_bare_ticket_request_asks_for_problem(handler, message):
    result = handler(FakeLLM("invalid"), message, _context())
    assert result["status"] == "needs_info"
    assert (
        result["reply"]
        == "Sure. What's going wrong? Tell me what you were trying to do and what happened."
    )


@pytest.mark.parametrize("handler", [ticket.run_single_ticket, ticket.run_hybrid_ticket])
def test_undraftable_detailed_ticket_still_declines(handler, observations):
    result = handler(FakeLLM("invalid"), "Please open a ticket. My site won't load.", _context())
    assert result["status"] == "declined"
    assert result["reply"] == "I couldn't prepare a ticket."


def test_ticket_draft_restores_format_even_on_error(monkeypatch):
    client = FakeLLM("unused")
    client.response_format = {"type": "json_object"}
    previous = client.response_format

    def fail(llm, issue, tenant, **kwargs):
        assert llm.response_format == ticket.ticket_assist.draft_response_format(tenant_id=tenant)
        raise RuntimeError("failed")

    monkeypatch.setattr(ticket.ticket_assist, "propose_draft", fail)
    with pytest.raises(RuntimeError, match="failed"):
        ticket.run_single_ticket(client, "Please open a ticket. My site won't load.", _context())
    assert client.response_format is previous


def test_hybrid_open_ticket_anyway_continues(observations):
    ctx = replace(
        _context(),
        shown_issues=("known-1",),
        continue_after_known_issue=True,
        known_issue_lookup=lambda message, context: tools.ToolResult(
            True, data={"items": [{"id": "known-1", "title": "Sign-in incident"}]}
        ),
    )
    result = ticket.run_hybrid_ticket(
        FakeLLM('{"topic_id":"account_access","fields":{}}'),
        "Open a ticket anyway about sign-in.",
        ctx,
    )
    assert result["status"] != "known_issue"
    assert ctx.store.values


@pytest.mark.parametrize(
    "message",
    [
        "My calendar isn't syncing.",
        "The Bookings calendar won’t sync.",
        "Calendar sync is delayed.",
    ],
)
def test_booking_sync_phrases_fill_the_catalog_issue(observations, message):
    model = FakeLLM('{"topic_id":"bookings","fields":{}}')
    result = ticket.run_hybrid_ticket(model, message, _context())
    assert result["status"] == "pending_approval"
    assert result["pending_approval"]["fields"]["issue"] == "calendar sync"


@pytest.mark.parametrize(
    "message",
    [
        "My Wix Bookings calendar is slow.",
        "It's not a calendar sync issue.",
        "My calendar won't sync. I also need help with staff.",
        "The calendar is fine. My bookings won't sync.",
    ],
)
def test_ambiguous_booking_issue_still_needs_clarification(observations, message):
    model = FakeLLM('{"topic_id":"bookings","fields":{}}')
    result = ticket.run_hybrid_ticket(model, message, _context())
    assert result["status"] == "needs_info"
    assert result["asked_field"] == "issue"
    assert "pending_approval" not in result


def test_hybrid_duplicate_proposes_comment_before_model(monkeypatch):
    ctx = _context()
    ticket_id = uuid4()
    monkeypatch.setattr(
        ticket,
        "run_tool",
        lambda name, args, context: tools.ToolResult(
            True,
            data={"items": [{"id": str(ticket_id)}]}
            if name == "query_my_tickets"
            else {"items": []},
        ),
    )
    monkeypatch.setattr(
        approval,
        "request_approval",
        lambda args, context: tools.ToolResult(
            True, data={"approval": {"action": args.action, "target_id": str(args.ticket_id)}}
        ),
    )

    class NoModel:
        def chat(self, *args):
            pytest.fail("Model called before fixed-topic duplicate check")

    result = ticket.run_hybrid_ticket(NoModel(), "Someone compromised my account.", ctx)
    assert result["status"] == "pending_approval"
    assert result["pending_approval"]["action"] == "add_comment"
    assert not ctx.store.values
