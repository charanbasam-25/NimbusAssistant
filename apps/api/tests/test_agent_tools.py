"""Agent research tool validation, result shaping, and access boundaries."""

from contextlib import contextmanager
from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from nimbus_api import dense
from nimbus_api.agent import tools
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.tickets import TicketOwner
from psycopg.types.json import Jsonb


def context(connection=None, *, tenant="nimbus-cloud", persona="guest", owner=None, store=None):
    return tools.ToolContext(
        connection if connection is not None else FakeConnection(),
        tenant,
        persona,
        load_tenant_config("nimbus-cloud"),
        owner,
        store,
    )


class FakeConnection:
    def __init__(self, rows=None, *, error=None):
        self.rows = rows or []
        self.error = error
        self.query = None
        self.calls = 0

    @contextmanager
    def transaction(self):
        yield self

    def execute(self, query, params):
        self.calls += 1
        self.query = query
        if self.error:
            error, self.error = self.error, None
            raise error
        return self

    def fetchall(self):
        return self.rows


def hit(document_id, content="snippet", *, title="Title", score=0.5, url="https://example.test"):
    return {
        "document_id": str(document_id),
        "source_path": f"path-{document_id}",
        "content": content,
        "title": title,
        "source_url": url,
        "score": score,
    }


def test_argument_models_forbid_extras_and_enforce_lengths():
    with pytest.raises(ValueError):
        tools.SearchKbArgs(query="bookings", tenant_id="other")
    with pytest.raises(ValueError):
        tools.SearchKbArgs(query="x" * 301)
    with pytest.raises(ValueError):
        tools.SearchKbArgs(query="booking", limit=11)
    with pytest.raises(ValueError):
        tools.CheckKnownIssuesArgs(topic="x" * 201)
    assert tools.SearchKbArgs(query="x").limit == 5


def test_run_tool_rejects_unknown_name_and_bad_json():
    ctx = context()
    assert tools.run_tool("admin", "{}", ctx).error == "unknown tool"
    assert tools.run_tool("search_kb", "{", ctx).error == "invalid JSON"


def test_search_kb_filters_type_caps_snippets_and_populates_evidence(monkeypatch):
    wanted, other = uuid4(), uuid4()
    observed_depth = []

    def fake_rank(*args):
        observed_depth.append(args[-1])
        return [hit(other, "wrong"), hit(wanted, "w" * 400)]

    monkeypatch.setattr(tools, "rank_answer_candidates", fake_rank)
    db = FakeConnection(
        [(str(wanted), "source-wanted", "known_issue"), (str(other), "source-other", "article")]
    )
    result = tools.run_tool(
        "search_kb", {"query": "booking", "article_type": "known_issue", "limit": 1}, context(db)
    )
    assert result.ok
    assert result.data["items"] == [
        {
            "id": str(wanted),
            "source_path": "source-wanted",
            "title": "Title",
            "url": "https://example.test",
            "article_type": "known_issue",
            "snippet": "w" * 300,
            "score": 0.5,
        }
    ]
    assert result.evidence_ids == [str(wanted)]
    assert result.data["items"][0]["source_path"] == "source-wanted"
    assert observed_depth == [100]


def test_search_kb_database_error_is_generic(monkeypatch):
    monkeypatch.setattr(tools, "rank_answer_candidates", lambda *args: [hit(uuid4())])
    result = tools.search_kb(
        tools.SearchKbArgs(query="booking"), context(FakeConnection(error=RuntimeError("secret")))
    )
    assert result.ok is False
    assert result.error == "search unavailable"
    assert "secret" not in result.error


def test_tool_database_error_does_not_break_next_tool_call(monkeypatch):
    article_id = uuid4()
    db = FakeConnection(
        [("A", "https://example.test", "article", "path-a", 0, "content")],
        error=RuntimeError("db down"),
    )
    monkeypatch.setattr(tools, "rank_answer_candidates", lambda *args: [hit(uuid4())])
    ctx = context(db)
    first = tools.search_kb(tools.SearchKbArgs(query="booking"), ctx)
    second = tools.read_article(tools.ReadArticleArgs(article_id=article_id), ctx)
    assert first.error == "search unavailable"
    assert second.ok


def test_read_article_caps_text_and_applies_tenant_persona_scope():
    article_id = uuid4()
    db = FakeConnection(
        [
            ("A", "https://example.test", "article", "path-a", 0, "z" * 5000),
            ("A", "https://example.test", "article", "path-a", 1, "y" * 5000),
        ]
    )
    result = tools.read_article(tools.ReadArticleArgs(article_id=article_id), context(db))
    assert len(result.data["text"]) == 8000
    assert result.data["source_path"] == "path-a"
    assert "d.tenant_id = %s" in db.query
    assert "d.region = ANY" in db.query
    assert "NOT c.flagged" in db.query


def test_read_article_invisible_id_is_not_found():
    result = tools.read_article(
        tools.ReadArticleArgs(article_id=uuid4()), context(FakeConnection(rows=[]))
    )
    assert result.ok is False
    assert result.error == "not found"


def test_unset_known_issue_threshold_keeps_legacy_search(monkeypatch):
    seen = []

    def fake(args, ctx):
        seen.append(args)
        return tools.ToolResult(ok=True, data={"items": []})

    monkeypatch.setattr(tools, "search_kb", fake)
    result = tools.check_known_issues(tools.CheckKnownIssuesArgs(topic="booking"), context())
    assert result.ok
    assert seen[0].article_type == "known_issue"
    assert seen[0].query == "booking"


@pytest.mark.parametrize("value", [-0.01, 1.01])
def test_known_issue_threshold_bounds(value):
    settings = context().config.retrieval.model_dump()
    with pytest.raises(ValueError, match="known_issue_min_similarity"):
        type(context().config.retrieval).model_validate(
            {**settings, "known_issue_min_similarity": value}
        )


@pytest.mark.integration
def test_known_issue_search_scopes_and_ranks_distinct_articles(monkeypatch):
    tenant = f"tool-test-{uuid4().hex}"
    spec = {"model": "fixture"}
    monkeypatch.setattr(dense, "model_spec", lambda: spec)
    monkeypatch.setattr(dense, "embed", lambda inputs: [[1] + [0] * 1023])
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):

        def insert(
            name,
            vectors,
            *,
            scope=tenant,
            kind="known_issue",
            region="global",
            audience="public",
            flagged=False,
        ):
            doc = db.execute(
                """INSERT INTO documents (tenant_id, source_url, source_commit, source_path, title,
                       audience, region, content_hash, metadata)
                   VALUES (%s, 'test://article', 'fixture', %s, %s, %s, %s, %s, %s)
                   RETURNING id""",
                (scope, name, name, audience, region, str(uuid4()), Jsonb({"article_type": kind})),
            ).fetchone()[0]
            for ordinal, vector in enumerate(vectors):
                db.execute(
                    """INSERT INTO chunks (tenant_id, document_id, ordinal, content, token_count,
                           embedding_input, content_hash, embedding, embedding_spec, flagged)
                       VALUES (%s, %s, %s, %s, 2, 'fixture', %s, %s::vector, %s, %s)""",
                    (
                        scope,
                        doc,
                        ordinal,
                        str(vector),
                        str(uuid4()),
                        str(vector + [0] * 1022),
                        Jsonb(spec),
                        flagged,
                    ),
                )
            return str(doc)

        best = insert("best", [[4, 3], [1, 0]])
        second = insert("second", [[1, 1]])
        insert("third", [[0, 1]])
        insert("foreign", [[1, 0]], scope=f"other-{uuid4().hex}")
        insert("ordinary", [[1, 0]], kind="article")
        insert("private", [[1, 0]], audience="internal")
        insert("regional", [[1, 0]], region="R1")
        insert("flagged", [[1, 0]], flagged=True)
        ctx = context(db, tenant=tenant)

        def check(threshold):
            settings = ctx.config.retrieval.model_copy(
                update={"known_issue_min_similarity": threshold}
            )
            config = ctx.config.model_copy(update={"retrieval": settings})
            result = tools.check_known_issues(
                tools.CheckKnownIssuesArgs(topic="booking"), replace(ctx, config=config)
            )
            assert result.ok
            assert result.evidence_ids == [item["id"] for item in result.data["items"]]
            return result.data["items"]

        items = check(0)
        assert [item["id"] for item in items] == [best, second]
        assert items[0]["snippet"] == "[1, 0]"
        assert items[1]["score"] == pytest.approx(2**-0.5)
        assert check(1) == items[:1]
        monkeypatch.setattr(dense, "embed", lambda inputs: [[0, -1] + [0] * 1022])
        assert check(0.5) == []


def test_tool_specs_require_every_property():
    for spec in tools.TOOL_SPECS:
        parameters = spec["function"]["parameters"]
        assert set(parameters["required"]) == set(parameters["properties"])


def test_ticket_tool_args_reject_identity_scope_fields_and_specs_are_separate():
    for model in (
        tools.LookupCatalogArgs,
        tools.GetMyTicketsArgs,
        tools.QueryMyTicketsArgs,
        tools.DraftTicketArgs,
    ):
        with pytest.raises(ValueError):
            model.model_validate({"owner_user_id": "x"})
        with pytest.raises(ValueError):
            model.model_validate({"tenant_id": "x"})
    assert not (
        {spec["function"]["name"] for spec in tools.TOOL_SPECS}
        & {spec["function"]["name"] for spec in tools.TICKET_TOOL_SPECS}
    )


def test_guest_ticket_tools_require_sign_in():
    ctx = context(tenant="wix")
    for name, args in (
        ("lookup_catalog", {}),
        ("get_my_tickets", {}),
        ("query_my_tickets", {}),
        ("draft_ticket", {"topic_id": "other"}),
    ):
        result = tools.run_tool(name, args, ctx)
        assert result.ok is False and result.error == "sign in required"


def test_wix_catalog_lookup_and_caps():
    owner = TicketOwner(uuid4(), "R1", "test@example.com", "wix")
    ctx = tools.ToolContext(FakeConnection(), "wix", "guest", load_tenant_config("wix"), owner)
    result = tools.run_tool("lookup_catalog", {}, ctx)
    assert result.ok and len(result.data["topics"]) == 13
    form = tools.run_tool("lookup_catalog", {"topic_id": "plans_billing"}, ctx)
    assert form.ok and len(form.data["fields"]) <= 5
    assert tools.GetMyTicketsArgs(limit=20).limit == 20


def test_query_my_tickets_forces_owner_tenant_and_read_only():
    class ReadOnlyConnection(FakeConnection):
        def __init__(self):
            super().__init__([{"id": "a", "subject": "S", "status": "open", "topic_id": "other"}])
            self.statements = []

        def execute(self, query, params=()):
            self.statements.append((str(query), params))
            return super().execute(query, params)

    connection = ReadOnlyConnection()
    owner = TicketOwner(uuid4(), "R1", "test@example.com", "wix")
    ctx = tools.ToolContext(connection, "wix", "guest", load_tenant_config("wix"), owner)
    result = tools.query_my_tickets(tools.QueryMyTicketsArgs(text="hello", limit=2), ctx)
    assert result.ok and result.data["items"][0]["topic"] == "other"
    assert "SET TRANSACTION READ ONLY" in connection.statements[0][0]
    sql, params = connection.statements[1]
    assert "owner_user_id = %s" in sql and "tenant_id = %s" in sql
    assert params[:2] == (owner.user_id, "wix")
    assert "hello" not in sql and "%hello%" in params


def test_ticket_draft_is_private_and_never_submits():
    class Store:
        def __init__(self):
            self.values = {}

        def set(self, key, value, **kwargs):
            self.values[key] = value
            return True

    store = Store()
    owner = TicketOwner(uuid4(), "R1", "test@example.com", "wix")
    ctx = tools.ToolContext(
        FakeConnection(), "wix", "guest", load_tenant_config("wix"), owner, store
    )
    before = ctx.connection.calls
    result = tools.run_tool("draft_ticket", {"topic_id": "plans_billing", "fields": {}}, ctx)
    assert result.ok and result.data["draft_id"] and result.data["revision"]
    assert "subject" in result.data["missing_fields"]
    assert store.values and ctx.connection.calls == before


@pytest.mark.integration
def test_read_article_rejects_other_tenant_and_region_ids():
    tenant = f"tool-test-{uuid4().hex}"
    article_ids = []
    with psycopg.connect(database_url()) as connection, connection.transaction(force_rollback=True):
        for doc_tenant, region in ((f"other-{uuid4().hex}", "global"), (tenant, "R1")):
            document_id = connection.execute(
                """INSERT INTO documents (tenant_id, source_url, source_commit, source_path, title,
                       audience, region, content_hash, metadata)
                   VALUES (%s, 'test://article', 'fixture', %s, 'Fixture', 'public', %s, %s, %s)
                   RETURNING id""",
                (
                    doc_tenant,
                    str(uuid4()),
                    region,
                    str(uuid4()),
                    Jsonb({"article_type": "article"}),
                ),
            ).fetchone()[0]
            connection.execute(
                """INSERT INTO chunks (tenant_id, document_id, ordinal, content, token_count,
                       embedding_input, content_hash) VALUES (%s, %s, 0, 'fixture content', 2,
                       'Fixture: fixture content', 'sha256:fixture')""",
                (doc_tenant, document_id),
            )
            article_ids.append(document_id)
        ctx = context(connection, tenant=tenant, persona="guest")
        for article_id in article_ids:
            result = tools.read_article(tools.ReadArticleArgs(article_id=article_id), ctx)
            assert result.ok is False
            assert result.error == "not found"
