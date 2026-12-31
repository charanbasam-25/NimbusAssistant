"""Local OpenInference spans. Only explicitly selected metadata reaches the exporter."""

import hmac
import os
import secrets
from contextlib import contextmanager
from functools import wraps
from inspect import signature

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult

from nimbus_api.access import persona_from_claims, tenant_from_claims
from nimbus_api.pii import mask_pii

_FIELDS = {
    "openinference.span.kind",
    "tenant_id",
    "persona",
    "intent",
    "status",
    "path",
    "answer_flow",
    "ticket_mode",
    "tool.name",
    "tool.ok",
    "llm.model_name",
    "llm.token_count.prompt",
    "llm.token_count.completion",
    "llm.token_count.total",
    "llm.finish_reason",
    "llm.duration_ms",
    "error.class",
    "retrieval.mode",
    "retrieval.limit",
    "retrieval.hit_count",
}
_PROCESS_KEY = secrets.token_bytes(32)
_tracer = trace.NoOpTracer()
_masked = False


class SafeExporter(SpanExporter):
    def __init__(self, exporter):
        self.exporter = exporter

    def export(self, spans):
        try:
            return self.exporter.export(spans)
        except Exception:  # noqa: BLE001 — Tracing failures must not interrupt requests.
            return SpanExportResult.FAILURE

    def shutdown(self):
        self.exporter.shutdown()


def configure(exporter=None):
    global _tracer, _masked
    _masked = os.getenv("TRACE_CONTENT") == "masked"
    if _masked and os.getenv("APP_ENV", "").lower() == "production":
        raise ValueError("TRACE_CONTENT=masked is forbidden in production")
    endpoint = os.getenv("PHOENIX_COLLECTOR_ENDPOINT")
    _tracer = trace.NoOpTracer()
    if not endpoint and exporter is None:
        return None
    try:
        if exporter is None:
            exporter = OTLPSpanExporter(endpoint=endpoint.rstrip("/") + "/v1/traces", timeout=3)
        provider = TracerProvider(resource=Resource({"service.name": "nimbus-api"}))
        provider.add_span_processor(BatchSpanProcessor(SafeExporter(exporter)))
        _tracer = provider.get_tracer("nimbus-api")
        return provider
    except Exception:  # noqa: BLE001 — Tracing failures must not interrupt requests.
        return None


def turn(name, claims, query, *, thread_id=None, config=None):
    return span(
        name,
        "CHAIN",
        tenant_id=tenant_from_claims(claims),
        persona=persona_from_claims(claims),
        user_id=claims.get("sub") if claims else None,
        thread_id=thread_id,
        answer_flow=config.answer_flow if config else None,
        **{"input.value": query},
    )


def outcome(current, result, **fields):
    result = result or {}
    annotate(
        current,
        status=result.get("status", "error"),
        path=result.get("answer_path"),
        **{"output.value": result.get("answer")},
        **fields,
    )


def annotate(span, **fields):
    if not span.is_recording():
        return
    for key, value in fields.items():
        if value is None:
            continue
        if key in ("user_id", "thread_id"):
            secret = os.getenv("TRACE_HASH_KEY", "").encode() or _PROCESS_KEY
            span.set_attribute(
                key + "_hash", hmac.digest(secret, str(value).encode(), "sha256").hex()
            )
        elif key in ("input.value", "output.value") and _masked and isinstance(value, str):
            span.set_attribute(key, mask_pii(value).text[:300])
        elif key == "llm.finish_reason" and value not in (
            "stop",
            "length",
            "tool_calls",
            "function_call",
            "content_filter",
            "error",
        ):
            continue
        elif key in _FIELDS and isinstance(value, (str, bool, int, float)):
            span.set_attribute(key, value)


@contextmanager
def span(name, kind, *, parent_context=None, **fields):
    # Exception events can contain the original request and stack trace.
    context = (
        trace.set_span_in_context(trace.NonRecordingSpan(parent_context))
        if parent_context
        else None
    )
    with _tracer.start_as_current_span(
        name, context=context, record_exception=False, set_status_on_exception=False
    ) as current:
        annotate(current, **{"openinference.span.kind": kind}, **fields)
        try:
            yield current
        except Exception as error:
            annotate(current, **{"error.class": type(error).__name__})
            current.set_status(trace.StatusCode.ERROR)
            raise


def node(name, function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with span(name, "CHAIN") as current:
            result = function(*args, **kwargs)
            if isinstance(result, dict):
                output = result.get("result") or {}
                annotate(
                    current,
                    intent=result.get("intent"),
                    status=result.get("status", output.get("status")),
                    path=output.get("answer_path"),
                )
            return result

    return wrapped


def search(mode, limit="limit"):
    def decorate(function):
        parameters = signature(function)

        @wraps(function)
        def wrapped(*args, **kwargs):
            if isinstance(_tracer, trace.NoOpTracer):
                return function(*args, **kwargs)
            bound = parameters.bind(*args, **kwargs)
            bound.apply_defaults()
            with span(
                function.__name__,
                "RETRIEVER",
                **{
                    "retrieval.mode": mode,
                    "retrieval.limit": bound.arguments[limit],
                },
            ) as current:
                hits = function(*args, **kwargs)
                annotate(current, **{"retrieval.hit_count": len(hits)})
                return hits

        return wrapped

    return decorate
