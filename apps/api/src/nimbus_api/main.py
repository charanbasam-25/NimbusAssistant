"""Nimbus API routes with lazy EdDSA authentication and access-scoped search."""

from __future__ import annotations

import json
import logging
import os
import re
from asyncio import gather
from collections.abc import AsyncIterator, Iterator
from contextlib import ExitStack, asynccontextmanager, closing, contextmanager
from contextvars import copy_context
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from time import perf_counter
from typing import Annotated, Any, Literal
from urllib.error import HTTPError
from uuid import UUID

import anyio
import jwt
import psycopg
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres import PostgresSaver
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints
from redis.exceptions import RedisError

from nimbus_api import readiness, ticket_assist, tickets, trace_review, tracing
from nimbus_api.access import Persona, guest_tenant, persona_from_claims, tenant_from_claims
from nimbus_api.agent import approval, graph
from nimbus_api.agent.graph import CASCADE_GRAPH, AnswerContext, execution_mode, research_fallback
from nimbus_api.agent.router import route_query
from nimbus_api.agent.tools import ToolContext
from nimbus_api.answer_metrics import ANSWERS, REGISTRY, observe_answer
from nimbus_api.answers import generate_answer, public_answer
from nimbus_api.auth import (
    TokenSettings,
    authenticate,
    issue_token,
    load_token_settings,
    verify_token,
)
from nimbus_api.config import (
    REPOSITORY_ROOT,
    AnswerPrompt,
    RetrievalMode,
    TenantConfig,
    TenantConfigError,
    TenantTool,
    database_url,
    load_tenant_config,
)
from nimbus_api.dense import (
    DenseUnavailable,
    search_answer_evidence,
    search_dense_pages,
    select_answer_evidence,
)
from nimbus_api.feedback import record_vote, register_answer
from nimbus_api.forget import forget_user
from nimbus_api.guardrails import check_input
from nimbus_api.hybrid import (
    answer_order,
    hybrid_candidates,
    hybrid_inputs,
    rank_answer_articles,
    rank_answer_candidates,
    rewritten_articles,
)
from nimbus_api.llm import ChatLLM, ChatServiceError, temporary_response_format
from nimbus_api.pii import mask_pii
from nimbus_api.query_rewrite import rewrite_query
from nimbus_api.rate_limit import answer_retry_after, get_rate_store
from nimbus_api.reranker import rerank_articles
from nimbus_api.retrieval import retrieval_hit, search_bm25, search_chunks, top_k_documents

logger = logging.getLogger(__name__)


def model_failure_fields(error: BaseException) -> tuple[int | None, str | None]:
    cause = error
    while cause is not None:
        if isinstance(cause, HTTPError):
            code = None
            try:
                payload = json.loads(cause.read())
                candidate = payload.get("error", {}).get("code")
                if isinstance(candidate, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", candidate):
                    code = candidate
            except (AttributeError, TypeError, ValueError):
                pass
            return cause.code, code
        cause = cause.__cause__
    return None, None


def validate_guest_tenant() -> None:
    guest_config = load_tenant_config(guest_tenant())
    if "retrieve" not in guest_config.enabled_tools:
        raise ValueError("NIMBUS_GUEST_TENANT must enable retrieval")


@asynccontextmanager
async def lifespan(app):
    validate_guest_tenant()
    provider = tracing.configure()
    try:
        yield
    finally:
        if provider:
            provider.shutdown()


app = FastAPI(title="Nimbus Support Assistant API", version="0.1.0", lifespan=lifespan)
CHAT_DIR = Path(__file__).with_name("web")
app.mount("/chat/assets", StaticFiles(directory=CHAT_DIR), name="chat-assets")


PAGE_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; "
    "img-src 'self' data:; connect-src 'self'; "
)


@app.get("/", include_in_schema=False)
def home_page() -> FileResponse:
    policy = PAGE_POLICY + "frame-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    return FileResponse(CHAT_DIR / "home.html", headers={"Content-Security-Policy": policy})


@app.get("/chat", include_in_schema=False)
def chat_page() -> FileResponse:
    policy = PAGE_POLICY + "frame-ancestors 'self'; base-uri 'none'"
    return FileResponse(CHAT_DIR / "index.html", headers={"Content-Security-Policy": policy})


@app.get("/health/live", tags=["health"])
async def liveness() -> dict[str, str]:
    """Confirm that the API process is accepting requests."""
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
async def ready() -> JSONResponse:
    spec, redis_ok, model_ok = await gather(
        run_in_threadpool(readiness.dense_model_ready),
        run_in_threadpool(readiness.rate_store_ready),
        run_in_threadpool(readiness.answer_model_ready, ChatLLM.from_env()),
    )
    db_ok, index_ok = await run_in_threadpool(readiness.database_ready, spec)
    checks = {
        "database": db_ok,
        "redis": redis_ok,
        "embedding_model": bool(spec),
        "embedding_index": index_ok,
        "answer_model": model_ok,
    }
    healthy = all(checks.values())
    return JSONResponse(
        {"status": "ready" if healthy else "not_ready", "checks": checks},
        status_code=200 if healthy else 503,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    body = generate_latest(REGISTRY) + trace_review.judgment_metrics()
    return Response(body, media_type=CONTENT_TYPE_LATEST)


def get_db_connection() -> Iterator[psycopg.Connection[Any]]:
    """Yield one database connection, translating connection failures to 503."""
    try:
        with psycopg.connect(database_url()) as connection:
            yield connection
    except psycopg.Error as error:
        raise HTTPException(status_code=503, detail="Database is unavailable") from error


@lru_cache(maxsize=1)
def get_token_settings() -> TokenSettings:
    """Load keys only for routes that need token signing or verification."""
    return load_token_settings(os.environ, base_dir=REPOSITORY_ROOT)


def _unauthorized() -> HTTPException:
    """Return a fresh challenge exception for every invalid credential."""
    return HTTPException(
        status_code=401,
        detail="Invalid or expired bearer token",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _authentication_not_configured() -> HTTPException:
    """Return a service error when configured JWT key files cannot be read."""
    return HTTPException(status_code=503, detail="Authentication is not configured")


def current_claims(
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any] | None:
    """Treat absent credentials as guest, but never downgrade a bad credential."""
    if authorization is None:
        return None
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized()
    try:
        settings = get_token_settings()
    except (OSError, ValueError) as error:
        raise _authentication_not_configured() from error
    try:
        return verify_token(settings, token.strip())
    except (jwt.PyJWTError, ValueError) as error:
        raise _unauthorized() from error


def check_answer_budget(
    request: Request,
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
) -> str:
    caller = "signed_in" if claims is not None else "guest"
    identity = (
        claims["sub"]
        if claims is not None
        else (request.client.host if request.client else "unknown-peer")
    )
    delivery = {
        "stream_answer": "stream",
        "chat": "chat",
        "resume_chat": "chat",
        "stream_chat": "chat",
        "stream_resume_chat": "chat",
    }.get(request.scope["route"].name, "json")
    try:
        retry = answer_retry_after(get_rate_store(), caller, identity)
    except (RedisError, ValueError) as error:
        ANSWERS.labels(delivery, caller, "limit_unavailable").inc()
        raise HTTPException(
            status_code=503, detail="Answer requests are temporarily unavailable"
        ) from error
    if retry:
        ANSWERS.labels(delivery, caller, "rate_limited").inc()
        raise HTTPException(
            status_code=429,
            detail="Answer request limit reached",
            headers={"Retry-After": str(retry), "Cache-Control": "no-store"},
        )
    return caller


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=3, max_length=1000)


class StreamAnswerRequest(AnswerRequest):
    review_opt_in: bool = Field(default=False, strict=True)


@app.get("/v1/trace-review/settings")
def review_settings() -> dict[str, bool]:
    return {"capture_enabled": trace_review.capture_enabled()}


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vote: Literal["helpful", "unhelpful"]


class RetrievalRequest(AnswerRequest):
    limit: int = Field(default=5, ge=1, le=20)
    mode: RetrievalMode = "keyword"


def check_chat_message(message: str) -> None:
    guardrail = check_input(message)
    if not guardrail.allowed:
        raise HTTPException(status_code=422, detail=guardrail.reason)


def check_query(query: str) -> None:
    if len(query.strip()) < 3:
        raise HTTPException(status_code=422, detail="query must contain at least 3 characters")
    check_chat_message(query)


def validate_retrieval_request(request: RetrievalRequest) -> RetrievalRequest:
    check_query(request.query)
    return request


def validate_answer_request(request: AnswerRequest) -> AnswerRequest:
    check_query(request.query)
    return request


def validate_stream_request(request: StreamAnswerRequest) -> StreamAnswerRequest:
    check_query(request.query)
    return request


@app.post("/auth/login", tags=["auth"])
def login(
    request: LoginRequest,
    connection: Annotated[psycopg.Connection[Any], Depends(get_db_connection)],
) -> dict[str, str | int]:
    """Check a user's password and return a short-lived EdDSA bearer token."""
    user = authenticate(connection, request.email, request.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    try:
        settings = get_token_settings()
        token = issue_token(settings, user[0], user[1], user[2], tenant_id=user[3])
    except (OSError, RuntimeError, ValueError) as error:
        raise HTTPException(status_code=503, detail="Authentication is unavailable") from error
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": settings.ttl_seconds,
    }


@app.get("/me", tags=["auth"])
def me(
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
) -> dict[str, Any]:
    """Describe the verified caller's persona without disclosing credentials."""
    if claims is None:
        config = tenant_config(guest_tenant())
        return {
            "persona": "guest",
            "product_name": config.product_name,
            "suggestions": config.suggestions,
            "home_topics": config.home_topics,
            "attribution": config.attribution,
        }
    persona: Persona = persona_from_claims(claims)
    config = tenant_config(tenant_from_claims(claims))
    return {
        "persona": persona,
        "answer_flow": config.answer_flow,
        "product_name": config.product_name,
        "suggestions": config.suggestions,
        "user_id": claims["sub"],
        "role": claims["role"],
        "region": claims["region"],
        "expires_at": claims["exp"],
    }


def data_owner(
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
) -> tuple[str, UUID]:
    if claims is None:
        raise _unauthorized()
    try:
        return tenant_from_claims(claims), UUID(claims["sub"])
    except ValueError as error:
        raise _unauthorized() from error


@app.delete("/v1/me/data", tags=["auth"])
def delete_my_data(
    owner: Annotated[tuple[str, UUID], Depends(data_owner)],
    connection: Annotated[psycopg.Connection[Any], Depends(get_db_connection)],
):
    try:
        with get_rate_store() as redis:
            counts = forget_user(connection, redis, PostgresSaver(connection), *owner)
    except RedisError as error:
        raise HTTPException(status_code=503, detail="Draft storage is unavailable") from error
    return {
        **counts,
        "retained": ["tickets", "ticket_comments", "approval_records"],
        "message": (
            "Your assistant history, drafts and feedback were deleted. "
            "Support tickets are kept as support records."
        ),
    }


def tenant_config(tenant_id: str) -> TenantConfig:
    try:
        return load_tenant_config(tenant_id)
    except TenantConfigError as error:
        raise HTTPException(status_code=503, detail="Tenant configuration unavailable") from error


def require_tool(config: TenantConfig, tool: TenantTool) -> None:
    if tool not in config.enabled_tools:
        raise HTTPException(status_code=403, detail="Tool unavailable for this tenant")


def enabled_tenant_tool(tenant_id: str, tool: TenantTool) -> TenantConfig:
    config = tenant_config(tenant_id)
    require_tool(config, tool)
    return config


@app.post("/v1/retrieval/search", tags=["retrieval"])
def retrieve(
    request: Annotated[RetrievalRequest, Depends(validate_retrieval_request)],
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
    connection: Annotated[psycopg.Connection[Any], Depends(get_db_connection)],
) -> dict[str, object]:
    """Search only the evidence visible to the verified caller's persona."""
    try:
        persona = persona_from_claims(claims)
        query = request.query
        tenant_id = tenant_from_claims(claims) if claims is not None else guest_tenant()
        settings = enabled_tenant_tool(tenant_id, "retrieve").retrieval
        mode = request.mode if "mode" in request.model_fields_set else settings.search_mode
        limit = request.limit if "limit" in request.model_fields_set else settings.top_k
        if mode in ("dense", "hybrid"):
            query = mask_pii(query).text
        depth = max(limit, settings.rerank_depth) if settings.rerank != "none" else limit
        search_query = query
        if settings.query_rewrite == "rewrite" and mode != "hybrid":
            search_query = rewrite_query(query, settings.query_rewrite)
        if settings.query_rewrite != "none" and mode == "hybrid":
            order, fused = rewritten_articles(
                connection, query, persona, tenant_id, settings, settings.hybrid_candidate_depth
            )
            hits = top_k_documents(answer_order(query, order, fused, settings), limit)
        elif mode == "dense":
            if settings.query_rewrite == "hyde":
                search_query = rewrite_query(query, settings.query_rewrite, settings=settings)
            hits = search_dense_pages(connection, search_query, persona, depth, tenant_id=tenant_id)
        elif mode == "hybrid":
            hits = top_k_documents(
                hybrid_candidates(
                    connection,
                    query,
                    persona,
                    tenant_id,
                    settings.weights,
                    depth=settings.hybrid_candidate_depth,
                ),
                depth,
            )
        elif mode == "bm25":
            hits = search_bm25(connection, search_query, persona, depth, tenant_id=tenant_id)
        else:
            hits = search_chunks(
                connection, search_query, persona, min(20, depth), tenant_id=tenant_id
            )
        if settings.rerank != "none" and not (
            settings.query_rewrite != "none" and mode == "hybrid"
        ):
            hits = top_k_documents(rerank_articles(query, hits, settings), limit)
        results = [retrieval_hit(hit) for hit in hits]
    except DenseUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"query": query, "persona": persona, "results": results}


@app.post("/v1/answers", tags=["answers"])
def answer(
    request: Annotated[AnswerRequest, Depends(validate_answer_request)],
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
    caller: Annotated[str, Depends(check_answer_budget)],
    connection: Annotated[psycopg.Connection[Any], Depends(get_db_connection)],
    llm: Annotated[ChatLLM, Depends(ChatLLM.from_env)],
) -> dict[str, Any]:
    """Use access-scoped evidence and release a citation-checked response."""
    started = perf_counter()
    result = None
    try:
        context = AnswerContext(
            raw_query=request.query,
            claims=claims,
            connection=connection,
            llm=llm,
            validate_query=check_query,
            resolve_config=lambda tenant: enabled_tenant_tool(tenant, "retrieve"),
            retrieve=answer_passages,
            generate=checked_answer,
            resolve_flow=answer_mode,
        )
        with tracing.turn("answers", claims, request.query) as current:
            result = CASCADE_GRAPH.invoke({}, context=context)["result"]
            tracing.outcome(current, result)
        return result
    finally:
        observe_answer("json", caller, result["status"] if result else "error", started, result)


def _resolved_flow(config: TenantConfig) -> graph.ExecutionMode:
    try:
        return execution_mode(config)
    except ValueError as error:
        raise HTTPException(status_code=503, detail="Answer mode is misconfigured") from error


def answer_mode(config: TenantConfig) -> Literal["direct", "cascade"]:
    mode = _resolved_flow(config)
    return "direct" if mode == "direct" else "cascade"


def answer_passages(connection, query, persona, tenant_id, config):
    settings = config.retrieval
    try:
        mode = settings.answer_mode
        if settings.query_rewrite != "none" or (
            settings.rerank != "none" and mode in {"dense", "hybrid", "bm25", "keyword"}
        ):
            hits = rank_answer_candidates(
                connection, query, persona, tenant_id, settings, settings.hybrid_candidate_depth
            )
            if mode.startswith("hybrid") or mode == "dense":
                return select_answer_evidence(
                    hits, settings.top_k, selection=settings.answer_selection
                )
            return top_k_documents(hits, settings.top_k)
        if mode == "dense":
            return search_answer_evidence(
                connection,
                query,
                persona,
                tenant_id=tenant_id,
                top_k=settings.top_k,
                selection=settings.answer_selection,
            )
        if mode == "hybrid":
            hits = hybrid_candidates(
                connection,
                query,
                persona,
                tenant_id,
                settings.weights,
                depth=settings.hybrid_candidate_depth,
            )
            return select_answer_evidence(hits, settings.top_k, selection=settings.answer_selection)
        if mode in {"hybrid-article-score", "hybrid-title-tie", "hybrid-article-score-title-tie"}:
            dense_hits, lexical = hybrid_inputs(
                connection,
                query,
                persona,
                tenant_id,
                settings.weights,
                depth=settings.hybrid_candidate_depth,
                prefer_postings=True,
            )
            order, fused = rank_answer_articles(
                query,
                dense_hits,
                lexical,
                settings.weights,
                mode=mode,
            )
            hits = answer_order(query, order, fused, settings)
            return select_answer_evidence(hits, settings.top_k, selection=settings.answer_selection)
        else:
            ranker = search_bm25 if mode == "bm25" else search_chunks
            hits = ranker(connection, query, persona, limit=20, tenant_id=tenant_id)
        return top_k_documents(hits, settings.top_k)
    except DenseUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


def checked_answer(
    llm,
    query,
    passages,
    persona,
    prompt: AnswerPrompt = "grounded-regional",
    max_tokens: int | None = None,
    answer_prompt: str = "v1",
):
    try:
        result = generate_answer(
            llm,
            query,
            passages,
            persona,
            prompt=prompt,
            max_tokens=max_tokens,
            answer_prompt=answer_prompt,
        )
    except RuntimeError as error:
        status, code = model_failure_fields(error)
        logger.warning(
            "Answer model unavailable error_class=%s http_status=%s provider_error_code=%s",
            type(error).__name__,
            status,
            code,
        )
        raise HTTPException(status_code=503, detail="Answer model unavailable") from error
    return {"persona": persona, **public_answer(result)}


def stream_event(event: str, **data: Any) -> str:
    return json.dumps({"type": event, **data}, ensure_ascii=False) + "\n"


@app.post("/v1/answers/stream", tags=["answers"], response_class=StreamingResponse)
async def stream_answer(
    request: Annotated[StreamAnswerRequest, Depends(validate_stream_request)],
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
    caller: Annotated[str, Depends(check_answer_budget)],
    connection: Annotated[psycopg.Connection[Any], Depends(get_db_connection)],
    llm: Annotated[ChatLLM, Depends(ChatLLM.from_env)],
) -> StreamingResponse:
    """Stream progress, then release only content that passed the answer checks."""
    query = mask_pii(request.query).text
    persona = persona_from_claims(claims)
    user_id = claims["sub"] if claims else None
    tenant_id = tenant_from_claims(claims) if claims is not None else guest_tenant()
    config = enabled_tenant_tool(tenant_id, "retrieve")
    mode = answer_mode(config)

    def retrieve_passages():
        with connection.transaction():
            return answer_passages(connection, query, persona, tenant_id, config)

    async def events(current) -> AsyncIterator[str]:
        started = perf_counter()
        outcome = "interrupted"
        result = None
        try:
            yield stream_event("progress", stage="retrieving")
            passages = await run_in_threadpool(retrieve_passages)
            yield stream_event("progress", stage="checking")
            result = await run_in_threadpool(
                checked_answer,
                llm,
                query,
                passages,
                persona,
                config.prompts.answer,
                config.retrieval.answer_max_tokens,
                config.retrieval.answer_prompt,
            )
            if mode == "cascade" and result["status"] != "answered":
                result = await run_in_threadpool(
                    research_fallback,
                    llm,
                    query,
                    ToolContext(connection, tenant_id, persona, config),
                )
            answer_id = await run_in_threadpool(
                register_answer,
                connection,
                user_id,
                persona,
                result["status"],
                tenant_id,
            )
            if request.review_opt_in and trace_review.capture_enabled():
                try:
                    await run_in_threadpool(
                        trace_review.capture, connection, answer_id, query, result
                    )
                except psycopg.Error:
                    # Optional review storage must never prevent a checked answer.
                    pass
            if result["status"] == "answered":
                text = result["answer"]
                for start in range(0, len(text), 64):
                    yield stream_event("delta", text=text[start : start + 64])
            else:
                result["sources"] = []
            outcome = result["status"]
            final = {
                key: value
                for key, value in result.items()
                if key != "answer" or outcome != "answered"
            }
            yield stream_event("complete", answer_id=str(answer_id), **final)
        except (HTTPException, psycopg.Error):
            outcome = "error"
            yield stream_event("error")
        finally:
            tracing.outcome(current, result)
            observe_answer("stream", caller, outcome, started, result)

    async def traced_events():
        with tracing.turn("answers", claims, request.query, config=config) as current:
            async for event in events(current):
                yield event

    return StreamingResponse(
        traced_events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@app.put("/v1/answers/{answer_id}/feedback", tags=["answers"])
def feedback(
    answer_id: UUID,
    request: FeedbackRequest,
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
    connection: Annotated[psycopg.Connection[Any], Depends(get_db_connection)],
) -> dict[str, str]:
    user_id = claims["sub"] if claims else None
    row = record_vote(
        connection,
        answer_id,
        user_id,
        persona_from_claims(claims),
        request.vote,
        tenant_from_claims(claims),
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Answer not found")
    return {"vote": row[0]}


def require_ticket_claims(
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
) -> dict[str, Any]:
    if claims is None:
        raise HTTPException(
            status_code=401,
            detail="Please log in to open a ticket",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return claims


def ticket_owner(
    claims: Annotated[dict[str, Any], Depends(require_ticket_claims)],
    connection: Annotated[psycopg.Connection[Any], Depends(get_db_connection)],
) -> tickets.TicketOwner:
    try:
        user_id = UUID(claims["sub"])
    except ValueError as error:
        raise _unauthorized() from error
    with connection.transaction():
        row = connection.execute(
            "SELECT email FROM users WHERE id = %s AND home_region = %s AND tenant_id = %s",
            (user_id, claims["region"], tenant_from_claims(claims)),
        ).fetchone()
    if row is None:
        raise _unauthorized()
    return tickets.TicketOwner(user_id, claims["region"], row[0], tenant_from_claims(claims))


def ticket_no_cache(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


ticket_router = APIRouter(
    prefix="/tickets", tags=["tickets"], dependencies=[Depends(ticket_no_cache)]
)
VerifiedTicketOwner = Annotated[tickets.TicketOwner, Depends(ticket_owner)]
TicketConnection = Annotated[psycopg.Connection[Any], Depends(get_db_connection)]


@ticket_router.get("/topics")
def ticket_topics(owner: VerifiedTicketOwner):
    enabled_tenant_tool(owner.tenant_id, "ticket_catalog")
    data, topics = tickets.catalog(owner.tenant_id)
    return {
        "catalog_version": data["catalog_version"],
        "topics": [
            {key: topic[key] for key in ("id", "label", "description")} for topic in topics.values()
        ],
    }


@ticket_router.get("/topics/{topic_id}")
def ticket_form(topic_id: str, owner: VerifiedTicketOwner):
    enabled_tenant_tool(owner.tenant_id, "ticket_catalog")
    topic = tickets.get_topic(topic_id, owner.tenant_id)
    return {
        "topic_id": topic_id,
        "label": topic["label"],
        "notice": topic.get("notice"),
        "fields": tickets.editable_fields(topic, owner.tenant_id),
        "locked": {"region": owner.region, "email": owner.email},
    }


@ticket_router.post("/drafts", status_code=201)
def create_ticket_draft(request: tickets.DraftInput, owner: VerifiedTicketOwner):
    enabled_tenant_tool(owner.tenant_id, "draft_ticket")
    return tickets.create_draft(get_rate_store(), owner, request)


@ticket_router.post("/assist")
def assist_ticket(request: ticket_assist.AssistanceRequest, owner: VerifiedTicketOwner):
    enabled_tenant_tool(owner.tenant_id, "assist_ticket")
    issue, code_removed = ticket_assist.masked_issue_with_notice(request.message)
    store = get_rate_store()
    try:
        retry = answer_retry_after(store, "signed_in", str(owner.user_id))
    except (RedisError, ValueError):
        return {"draft": None, "reply": ticket_assist.CODE_NOTICE if code_removed else None}
    if retry:
        return {"draft": None, "reply": ticket_assist.CODE_NOTICE if code_removed else None}
    llm = ChatLLM.from_env()
    llm.timeout = 15
    llm.max_tokens = 300
    with temporary_response_format(
        llm, ticket_assist.draft_response_format(tenant_id=owner.tenant_id)
    ):
        proposal = ticket_assist.propose_draft(llm, issue, owner.tenant_id)
    return {
        "draft": tickets.create_draft(store, owner, proposal, assisted=True) if proposal else None,
        "reply": ticket_assist.CODE_NOTICE if code_removed else None,
    }


@ticket_router.post("/drafts/{draft_id}/follow-up")
def ticket_follow_up(draft_id: UUID, request: tickets.FollowUpReply, owner: VerifiedTicketOwner):
    enabled_tenant_tool(owner.tenant_id, "draft_ticket")
    return tickets.reply_to_follow_up(get_rate_store(), owner, draft_id, request)


@ticket_router.get("/drafts/{draft_id}")
def read_ticket_draft(draft_id: UUID, owner: VerifiedTicketOwner):
    enabled_tenant_tool(owner.tenant_id, "draft_ticket")
    _, draft = tickets.load_draft(get_rate_store(), owner, draft_id)
    return tickets.public_draft(draft_id, draft, owner)


@ticket_router.patch("/drafts/{draft_id}")
def edit_ticket_draft(draft_id: UUID, request: tickets.DraftEdit, owner: VerifiedTicketOwner):
    enabled_tenant_tool(owner.tenant_id, "draft_ticket")
    return tickets.edit_draft(get_rate_store(), owner, draft_id, request)


@ticket_router.post("/{draft_id}/confirm")
def confirm_ticket(
    draft_id: UUID,
    request: tickets.Confirmation,
    owner: VerifiedTicketOwner,
    connection: TicketConnection,
):
    # Agentic tenants submit only through chat approval. Other tenants use this form path.
    config = tenant_config(owner.tenant_id)
    if config.answer_flow == "agentic":
        raise HTTPException(status_code=409, detail="Use chat approval for this workspace.")
    require_tool(config, "submit_ticket")
    store = get_rate_store()
    with connection.transaction():
        submitted = tickets.confirm_draft(connection, store, owner, draft_id, request.revision)
    tickets.discard_submitted_draft(store, owner, draft_id)
    return submitted


@ticket_router.get("")
def list_my_tickets(owner: VerifiedTicketOwner, connection: TicketConnection):
    enabled_tenant_tool(owner.tenant_id, "ticket_catalog")
    return {"tickets": tickets.my_tickets(connection, owner)}


app.include_router(ticket_router)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    thread_id: str | None = None


class TicketOfferDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accept: StrictBool


class ChatResumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: StrictBool | TicketOfferDecision | approval.ResumeApproval


def chat_claims(
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
) -> dict[str, Any]:
    if claims is None:
        raise _unauthorized()
    return claims


class _ChatConflict(HTTPException):
    def __init__(self, error: graph.ThreadBusyError | graph.ThreadConflictError):
        super().__init__(status_code=409, detail=str(error))
        self.code = error.code


@app.exception_handler(_ChatConflict)
async def _chat_conflict_response(request: Request, error: _ChatConflict):
    return JSONResponse(
        status_code=error.status_code, content={"detail": error.detail, "code": error.code}
    )


@contextmanager
def _chat_errors():
    try:
        yield
    except PermissionError as error:
        raise HTTPException(status_code=404, detail="Conversation not found") from error
    except (graph.ThreadBusyError, graph.ThreadConflictError) as error:
        raise _ChatConflict(error) from error
    except graph.InvalidDecisionError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except (ChatServiceError, DenseUnavailable, RedisError, psycopg.Error) as error:
        raise HTTPException(status_code=503, detail="Chat is temporarily unavailable") from error


def _pending_chat(interrupts):
    if not interrupts:
        return None
    payload = interrupts[0].value
    if "offer" in payload:
        return {"kind": "ticket_offer", "offer": payload["offer"]}
    fields = ("action", "topic", "fields", "revision", "ticket", "comment")
    return {"kind": "approval", **{key: payload[key] for key in fields if key in payload}}


def _chat_reply(state):
    result = state["result"]
    if result.get("reason") in {"model unavailable", "search unavailable", "agent unavailable"}:
        raise HTTPException(status_code=503, detail="Chat is temporarily unavailable")
    source_fields = ("number", "id", "title", "heading", "source_path", "source_url", "url")
    reply = {
        "thread_id": state.get("thread_id"),
        "status": result["status"],
        "answer": result.get("answer", result.get("reply", "")),
        "sources": [
            {key: source[key] for key in source_fields if key in source}
            for source in result.get("sources", [])
        ],
        "intent": state.get("intent"),
        "pending": _pending_chat(state.get("__interrupt__")),
    }
    if result["status"] in {"approved", "already_approved"}:
        outcome = state.get("approval_result", {}).get("result", {})
        if outcome.get("status") == "submitted":
            reply["ticket_id"] = outcome["ticket_id"]
    return reply


def _stateless_chat(context, config, *, streaming):
    decision = route_query(
        context.llm,
        mask_pii(context.raw_query).text,
        product_name=config.product_name,
        version=config.prompts.router,
        raise_unavailable=True,
    )
    if decision.intent in {"create_ticket", "ticket_status", "feature_request"}:
        result = {
            "status": "withheld",
            "answer": "Ticket help in chat is temporarily unavailable. Please use the ticket form.",
        }
        return {"intent": decision.intent, "result": result}
    if streaming:
        state = yield from _stream_state(graph.stream_chat_graph(CASCADE_GRAPH, context, {}))
    else:
        state = CASCADE_GRAPH.invoke({}, context=context)
    return {**state, "intent": decision.intent}


def _stream_state(events):
    for event in events:
        if event["type"] == "result":
            return event["state"]
        yield event
    raise HTTPException(status_code=503, detail="Chat is temporarily unavailable")


def _chat_events(message, thread_id, decision, claims, caller, connection, llm, *, streaming):
    # Each stream step may run on a different worker. Keep the turn's context
    # with the generator, including cleanup after an interrupted response.
    context = copy_context()
    events = _traced_chat(message, thread_id, decision, claims, caller, connection, llm, streaming)
    try:
        while (event := context.run(next, events, None)) is not None:
            yield event
    finally:
        context.run(events.close)


def _traced_chat(message, thread_id, decision, claims, caller, connection, llm, streaming):
    with tracing.turn("chat", claims, message, thread_id=thread_id) as current:
        yield from _run_chat(
            message, thread_id, decision, claims, caller, connection, llm, streaming, current
        )


def _run_chat(message, thread_id, decision, claims, caller, connection, llm, streaming, current):
    started = perf_counter()
    result = None
    outcome = "error"
    try:
        with _chat_errors(), ExitStack() as resources:
            tenant_id = tenant_from_claims(claims)
            config = enabled_tenant_tool(tenant_id, "retrieve")
            # Guests use the configured public workspace through stateless chat.
            if claims is None:
                tenant_id = guest_tenant()
                config = enabled_tenant_tool(tenant_id, "retrieve")
                config = config.model_copy(update={"answer_flow": "agentic"})
            flow = _resolved_flow(config)
            tracing.annotate(current, answer_flow=flow, ticket_mode=config.ticket_mode)
            owner = ticket_owner(claims, connection) if claims is not None else None
            if thread_id is not None and owner is None:
                raise PermissionError("guest thread")
            context = AnswerContext(
                raw_query=message,
                claims=claims,
                connection=connection,
                llm=llm,
                validate_query=check_chat_message,
                resolve_config=lambda tenant: config,
                retrieve=answer_passages,
                generate=checked_answer,
                ticket_owner=owner,
                resolve_flow=lambda _: flow,
                guest_tenant=tenant_id if claims is None else None,
                raise_unavailable=True,
            )
            if decision is None:
                check_chat_message(message)
            if flow != "agentic":
                if thread_id is not None:
                    graph.read_thread(database_url(), owner, thread_id)
                if decision is not None:
                    raise graph.ThreadConflictError(
                        "Chat interactions are temporarily unavailable.", code="no_pending"
                    )
                if streaming:
                    yield {"type": "step", "name": "gate", "state": "start"}
                    yield {"type": "step", "name": "gate", "state": "end"}
                    yield {"type": "step", "name": "answer", "state": "start"}
                state = yield from _stateless_chat(context, config, streaming=streaming)
                if streaming:
                    path = "research" if state["result"].get("fallback") else "direct"
                    yield {"type": "step", "name": "answer", "state": "end", "path": path}
            elif owner is None:
                if streaming:
                    state = yield from _stream_state(
                        graph.stream_chat_graph(graph.AGENTIC_GRAPH, context, {})
                    )
                else:
                    state = graph.AGENTIC_GRAPH.invoke({}, context=context)
            else:
                context = replace(context, ticket_store=get_rate_store())
                options = {
                    "thread_id": thread_id,
                    "resume": decision,
                    "require_existing": thread_id is not None,
                }
                if streaming:
                    events = graph.stream_agentic_turn(database_url(), context, **options)
                    state = yield from _stream_state(resources.enter_context(closing(events)))
                else:
                    state = graph.run_agentic_turn(database_url(), context, **options)
            result = state["result"]
            reply = _chat_reply(state)
            tracing.outcome(current, result, intent=reply["intent"], thread_id=reply["thread_id"])
            outcome = reply["status"]
            yield {"type": "answer", **reply} if streaming else reply
    except GeneratorExit:
        if streaming:
            outcome = "interrupted"
        raise
    finally:
        observe_answer("chat", caller, outcome, started, result)


def _chat_turn(message, thread_id, decision, claims, caller, connection, llm, *, streaming=False):
    events = _chat_events(
        message, thread_id, decision, claims, caller, connection, llm, streaming=streaming
    )
    if streaming:
        # FastAPI runs this synchronous endpoint in its threadpool. Resolve the
        # first event before StreamingResponse commits the HTTP status.
        first = next(events)
        return _ChatStream(_chat_lines(first, events), media_type="application/x-ndjson")
    with closing(events):
        return next(events)


def _error_line(error):
    detail = error.detail if isinstance(error.detail, str) else "Invalid chat request"
    if isinstance(error, _ChatConflict):
        return stream_event("error", status=error.status_code, detail=detail, code=error.code)
    return stream_event("error", status=error.status_code, detail=detail)


async def _chat_lines(first, events):
    try:
        yield stream_event(first.pop("type"), **first)
        while (event := await run_in_threadpool(next, events, None)) is not None:
            yield stream_event(event.pop("type"), **event)
    except HTTPException as error:
        yield _error_line(error)
    except Exception as error:  # noqa: BLE001 — Terminate a failed stream without exposing internal details.
        if isinstance(error, ChatServiceError):
            logger.warning(
                "Chat model unavailable error_class=%s http_status=%s provider_error_code=%s",
                type(error).__name__,
                *model_failure_fields(error),
            )
        yield stream_event("error", status=503, detail="Chat is temporarily unavailable")
    finally:
        with anyio.CancelScope(shield=True):
            await run_in_threadpool(events.close)
    yield stream_event("done")


class _ChatStream(StreamingResponse):
    async def stream_response(self, send):
        try:
            await super().stream_response(send)
        finally:
            # A disconnect while sending a chunk can leave the generator suspended.
            with anyio.CancelScope(shield=True):
                await self.body_iterator.aclose()


class _ChatStreamRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                return await handler(request)
            except RequestValidationError:
                error = HTTPException(status_code=422, detail="Invalid chat request")
            except HTTPException as exc:
                error = exc
            return Response(
                _error_line(error) + stream_event("done"),
                status_code=error.status_code,
                media_type="application/x-ndjson",
                headers=error.headers,
            )

        return handle


chat_router = APIRouter(prefix="/v1/chat", tags=["chat"], dependencies=[Depends(ticket_no_cache)])


@chat_router.post("")
def chat(
    request: ChatRequest,
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
    caller: Annotated[str, Depends(check_answer_budget)],
    connection: TicketConnection,
    llm: Annotated[ChatLLM, Depends(ChatLLM.from_env)],
):
    return _chat_turn(request.message, request.thread_id, None, claims, caller, connection, llm)


@chat_router.post("/{thread_id}/resume")
def resume_chat(
    thread_id: str,
    request: ChatResumeRequest,
    claims: Annotated[dict[str, Any], Depends(chat_claims)],
    caller: Annotated[str, Depends(check_answer_budget)],
    connection: TicketConnection,
    llm: Annotated[ChatLLM, Depends(ChatLLM.from_env)],
):
    return _chat_turn("", thread_id, _resume_decision(request), claims, caller, connection, llm)


def _resume_decision(request):
    decision = request.decision
    if isinstance(decision, TicketOfferDecision):
        decision = decision.accept
    elif isinstance(decision, approval.ResumeApproval):
        decision = decision.model_dump(mode="json")
    return decision


@chat_router.get("/{thread_id}")
def get_chat(
    thread_id: str,
    claims: Annotated[dict[str, Any], Depends(chat_claims)],
    connection: TicketConnection,
):
    with _chat_errors():
        owner = ticket_owner(claims, connection)
        snapshot, in_progress = graph.read_thread(database_url(), owner, thread_id)
        return {
            "thread_id": thread_id,
            "in_progress": in_progress,
            "history": [
                {"role": turn["role"], "content": mask_pii(turn["content"]).text}
                for turn in snapshot.values.get("history", [])
            ],
            "pending": _pending_chat(snapshot.interrupts),
        }


app.include_router(chat_router)


chat_stream_router = APIRouter(
    prefix="/v1/chat",
    tags=["chat"],
    dependencies=[Depends(ticket_no_cache)],
    route_class=_ChatStreamRoute,
)


@chat_stream_router.post("/stream", response_class=StreamingResponse)
def stream_chat(
    request: ChatRequest,
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
    caller: Annotated[str, Depends(check_answer_budget)],
    connection: TicketConnection,
    llm: Annotated[ChatLLM, Depends(ChatLLM.from_env)],
):
    return _chat_turn(
        request.message, request.thread_id, None, claims, caller, connection, llm, streaming=True
    )


@chat_stream_router.post("/{thread_id}/resume/stream", response_class=StreamingResponse)
def stream_resume_chat(
    thread_id: str,
    request: ChatResumeRequest,
    claims: Annotated[dict[str, Any], Depends(chat_claims)],
    caller: Annotated[str, Depends(check_answer_budget)],
    connection: TicketConnection,
    llm: Annotated[ChatLLM, Depends(ChatLLM.from_env)],
):
    return _chat_turn(
        "", thread_id, _resume_decision(request), claims, caller, connection, llm, streaming=True
    )


app.include_router(chat_stream_router)


def require_admin_claims(
    claims: Annotated[dict[str, Any] | None, Depends(current_claims)],
) -> dict[str, Any]:
    if claims is None:
        raise _unauthorized()
    if claims["role"] != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return claims


def reviewer_scope(
    claims: Annotated[dict[str, Any], Depends(require_admin_claims)],
    connection: TicketConnection,
) -> tuple[str, str]:
    try:
        user_id = UUID(claims["sub"])
    except ValueError as error:
        raise _unauthorized() from error
    row = connection.execute(
        "SELECT home_region FROM users WHERE id = %s AND role = 'admin' AND home_region = %s AND tenant_id = %s",
        (user_id, claims["region"], tenant_from_claims(claims)),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=403, detail="Administrator access required")
    return row[0], tenant_from_claims(claims)


@app.get("/admin/trace-review", tags=["review"])
def trace_sample(
    scope: Annotated[tuple[str, str], Depends(reviewer_scope)], connection: TicketConnection
) -> JSONResponse:
    return JSONResponse(
        jsonable_encoder({"traces": trace_review.list_sample(connection, scope[0], scope[1])}),
        headers={"Cache-Control": "no-store"},
    )


@app.put("/admin/trace-review/{answer_id}/judgment", tags=["review"])
def judge_trace(
    answer_id: UUID,
    judgment: trace_review.Judgment,
    scope: Annotated[tuple[str, str], Depends(reviewer_scope)],
    connection: TicketConnection,
) -> Response:
    if not trace_review.set_judgment(connection, scope[0], answer_id, judgment, scope[1]):
        raise HTTPException(status_code=404, detail="Review trace not found")
    # The authorization query opened the outer transaction.
    connection.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
