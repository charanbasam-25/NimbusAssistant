"""Access-scoped research tools for the Nimbus agent workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from nimbus_api.access import PERSONA_ACCESS, Persona
from nimbus_api.config import TenantConfig
from nimbus_api.dense import dense_candidates, select_answer_evidence
from nimbus_api.hybrid import (
    hybrid_candidates,
    hybrid_inputs,
    promote_article_heads,
    rank_answer_articles,
)
from nimbus_api.retrieval import search_bm25, search_chunks, top_k_documents


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SearchKbArgs(ToolArgs):
    query: str = Field(min_length=1, max_length=300)
    article_type: Literal["article", "feature_request", "known_issue"] | None = None
    limit: int = Field(default=5, ge=1, le=10)


class ReadArticleArgs(ToolArgs):
    article_id: UUID = Field(strict=False)


class CheckKnownIssuesArgs(ToolArgs):
    topic: str = Field(min_length=1, max_length=200)


@dataclass(frozen=True)
class ToolContext:
    connection: Any
    tenant_id: str
    persona: Persona
    config: TenantConfig


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    data: dict[str, Any] | None = None
    error: str | None = None
    evidence_ids: list[str] = field(default_factory=list)


def _ranked_candidates(query: str, context: ToolContext) -> list[dict[str, Any]]:
    settings = context.config.retrieval
    mode = settings.answer_mode
    if mode == "dense":
        return select_answer_evidence(
            dense_candidates(context.connection, query, context.persona, context.tenant_id, limit=40),
            40,
            selection=settings.answer_selection,
        )[:40]
    if mode == "hybrid":
        hits = hybrid_candidates(
            context.connection,
            query,
            context.persona,
            context.tenant_id,
            settings.weights,
            depth=min(40, settings.hybrid_candidate_depth),
        )
        return select_answer_evidence(hits, 40, selection=settings.answer_selection)[:40]
    if mode in {"hybrid-article-score", "hybrid-title-tie", "hybrid-article-score-title-tie"}:
        dense_hits, lexical = hybrid_inputs(
            context.connection,
            query,
            context.persona,
            context.tenant_id,
            settings.weights,
            depth=min(40, settings.hybrid_candidate_depth),
            prefer_postings=True,
        )
        order, fused = rank_answer_articles(query, dense_hits, lexical, settings.weights, mode=mode)
        return promote_article_heads(fused, order, 40)[:40]
    ranker = search_bm25 if mode == "bm25" else search_chunks
    hits = (
        ranker(context.connection, query, context.persona, limit=40, tenant_id=context.tenant_id)
        if mode == "bm25"
        else ranker(context.connection, query, context.persona, limit=20, tenant_id=context.tenant_id)
    )
    return top_k_documents(hits, 40)


def search_kb(args: SearchKbArgs, context: ToolContext) -> ToolResult:
    try:
        hits = _ranked_candidates(args.query, context)
        ids = list(dict.fromkeys(hit["document_id"] for hit in hits))
        if not ids:
            return ToolResult(ok=True, data={"items": []})
        rows = context.connection.execute(
            "SELECT id::text, metadata->>'article_type' FROM documents "
            "WHERE tenant_id = %s AND id = ANY(%s::uuid[])",
            (context.tenant_id, ids),
        ).fetchall()
        types = {str(row[0]): row[1] for row in rows}
        items = []
        seen = set()
        for hit in hits:
            document_id = str(hit["document_id"])
            article_type = types.get(document_id)
            if document_id in seen or (args.article_type and article_type != args.article_type):
                continue
            seen.add(document_id)
            items.append(
                {
                    "id": document_id,
                    "title": hit.get("title") or "",
                    "url": hit.get("source_url") or "",
                    "article_type": article_type,
                    "snippet": (hit.get("content") or "")[:300],
                    "score": float(hit.get("score") or 0),
                }
            )
            if len(items) == args.limit:
                break
        return ToolResult(ok=True, data={"items": items}, evidence_ids=[item["id"] for item in items])
    except Exception:
        return ToolResult(ok=False, error="search unavailable")


def read_article(args: ReadArticleArgs, context: ToolContext) -> ToolResult:
    try:
        audiences, regions = PERSONA_ACCESS[context.persona]
        rows = context.connection.execute(
            """SELECT d.title, d.source_url, d.metadata->>'article_type', c.ordinal, c.content
               FROM documents d JOIN chunks c
                 ON c.document_id = d.id AND c.tenant_id = d.tenant_id
               WHERE d.id = %s AND d.tenant_id = %s
                 AND d.audience = ANY(%s::text[]) AND d.region = ANY(%s::text[])
                 AND NOT c.flagged
               ORDER BY c.ordinal""",
            (args.article_id, context.tenant_id, audiences, regions),
        ).fetchall()
        if not rows:
            return ToolResult(ok=False, error="not found")
        title, url, article_type = rows[0][:3]
        remaining = 8000
        chunks = []
        for row in rows:
            if remaining <= 0:
                break
            text = row[4][:remaining]
            chunks.append(text)
            remaining -= len(text)
        article_text = "\n".join(chunks)[:8000]
        return ToolResult(
            ok=True,
            data={"title": title, "url": url, "article_type": article_type, "text": article_text},
            evidence_ids=[str(args.article_id)],
        )
    except Exception:
        return ToolResult(ok=False, error="search unavailable")


def check_known_issues(args: CheckKnownIssuesArgs, context: ToolContext) -> ToolResult:
    try:
        return search_kb(SearchKbArgs(query=args.topic, article_type="known_issue"), context)
    except Exception:
        return ToolResult(ok=False, error="search unavailable")


def _tool_spec(name: str, description: str, model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    schema.pop("title", None)
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": schema, "strict": True},
    }


TOOL_SPECS = [
    _tool_spec("search_kb", "Search access-scoped support knowledge.", SearchKbArgs),
    _tool_spec("read_article", "Read an access-scoped support article.", ReadArticleArgs),
    _tool_spec("check_known_issues", "Find known issues for a topic.", CheckKnownIssuesArgs),
]

_TOOLS = {
    "search_kb": (SearchKbArgs, search_kb),
    "read_article": (ReadArticleArgs, read_article),
    "check_known_issues": (CheckKnownIssuesArgs, check_known_issues),
}


def run_tool(name: str, raw_args: str | dict[str, Any], context: ToolContext) -> ToolResult:
    if name not in _TOOLS:
        return ToolResult(ok=False, error="unknown tool")
    if isinstance(raw_args, str):
        import json

        try:
            raw_args = json.loads(raw_args)
        except (ValueError, TypeError):
            return ToolResult(ok=False, error="invalid JSON")
    if not isinstance(raw_args, dict):
        return ToolResult(ok=False, error="invalid arguments")
    model, function = _TOOLS[name]
    try:
        args = model.model_validate(raw_args)
    except (ValueError, TypeError):
        return ToolResult(ok=False, error="invalid arguments")
    return function(args, context)
