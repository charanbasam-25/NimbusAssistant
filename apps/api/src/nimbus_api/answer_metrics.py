"""Prometheus metrics for answer delivery with bounded labels."""

from time import perf_counter

from prometheus_client import CollectorRegistry, Counter, Histogram

REGISTRY = CollectorRegistry()
ANSWERS = Counter(
    "nimbus_answer_requests_total",
    "Answer requests by delivery, caller type and outcome.",
    ("delivery", "caller", "outcome"),
    registry=REGISTRY,
)
DURATION = Histogram(
    "nimbus_answer_duration_seconds",
    "Time from answer admission to completion or failure.",
    ("delivery", "caller"),
    buckets=(0.1, 0.25, 0.5, 1, 2, 4, 6, 10, 20, 60, 120),
    registry=REGISTRY,
)
TOKENS = Counter(
    "nimbus_answer_model_tokens_total",
    "Tokens reported by the answer model, including any citation revision.",
    ("delivery", "direction"),
    registry=REGISTRY,
)


def observe_answer(delivery, caller, outcome, started, result):
    ANSWERS.labels(delivery, caller, outcome).inc()
    DURATION.labels(delivery, caller).observe(perf_counter() - started)
    for direction, field in (("input", "prompt_tokens"), ("output", "completion_tokens")):
        count = (result or {}).get("usage", {}).get(field)
        if isinstance(count, int) and count >= 0:
            TOKENS.labels(delivery, direction).inc(count)
