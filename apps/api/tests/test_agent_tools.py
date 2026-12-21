"""Agent research tool validation, result shaping, and access boundaries."""

from uuid import uuid4
from contextlib import contextmanager

import psycopg
import pytest
from psycopg.types.json import Jsonb

from nimbus_api.agent import tools
from nimbus_api.config import database_url, load_tenant_config


def context(connection=None, *, tenant="nimbus-cloud", persona="guest"):
    return tools.ToolContext(
        connection if connection is not None else FakeConnection(),
        tenant,
        persona,
        load_tenant_config("nimbus-cloud"),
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
    db = FakeConnection([(str(wanted), "source-wanted", "known_issue"), (str(other), "source-other", "article")])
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
    result = tools.search_kb(tools.SearchKbArgs(query="booking"), context(FakeConnection(error=RuntimeError("secret"))))
    assert result.ok is False
    assert result.error == "search unavailable"
    assert "secret" not in result.error


def test_tool_database_error_does_not_break_next_tool_call(monkeypatch):
    article_id = uuid4()
    db = FakeConnection(
        [("A", "https://example.test", "article", "path-a", 0, "content")], error=RuntimeError("db down")
    )
    monkeypatch.setattr(tools, "rank_answer_candidates", lambda *args: [hit(uuid4())])
    ctx = context(db)
    first = tools.search_kb(tools.SearchKbArgs(query="booking"), ctx)
    second = tools.read_article(tools.ReadArticleArgs(article_id=article_id), ctx)
    assert first.error == "search unavailable"
    assert second.ok


def test_read_article_caps_text_and_applies_tenant_persona_scope():
    article_id = uuid4()
    db = FakeConnection([("A", "https://example.test", "article", "path-a", 0, "z" * 5000),
                         ("A", "https://example.test", "article", "path-a", 1, "y" * 5000)])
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


def test_check_known_issues_delegates_with_type_filter(monkeypatch):
    seen = []

    def fake(args, ctx):
        seen.append(args)
        return tools.ToolResult(ok=True, data={"items": []})

    monkeypatch.setattr(tools, "search_kb", fake)
    result = tools.check_known_issues(tools.CheckKnownIssuesArgs(topic="booking"), context())
    assert result.ok
    assert seen[0].article_type == "known_issue"
    assert seen[0].query == "booking"


def test_tool_specs_require_every_property():
    for spec in tools.TOOL_SPECS:
        parameters = spec["function"]["parameters"]
        assert set(parameters["required"]) == set(parameters["properties"])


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
                (doc_tenant, str(uuid4()), region, str(uuid4()), Jsonb({"article_type": "article"})),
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
