"""Capture consented, masked traces and expose aggregate human judgments."""

import os
import re
from typing import Literal, get_args

import psycopg
from prometheus_client import CollectorRegistry, Gauge, generate_latest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, model_validator

from nimbus_api.access import DEFAULT_TENANT
from nimbus_api.config import database_url
from nimbus_api.pii import CARD, EMAIL, _luhn_valid, mask_pii

LOW_SCORE = 0.45
FailureCategory = Literal[
    "wrong_page",
    "right_page_wrong_chunk",
    "split_code_example",
    "ignores_context",
    "over_abstains",
    "under_abstains",
    "bad_citation",
    "region_confusion",
    "other",
]
SECRETS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)"
    r"|\beyJ[\w-]+\.[\w-]+\.[\w-]+\b"
    r"|(?i:\b(?:password|api[_ -]?key|access[_ -]?token)\s*[:=]\s*[^\s,;]+)"
)
SAMPLE = """
WITH sample AS (
    SELECT t.answer_id
    FROM trace_review t JOIN answer_feedback f USING (answer_id)
    WHERE t.tenant_id = f.tenant_id {scope}
      AND t.expires_at > now() AND t.created_at >= now() - interval '168 hours'
    ORDER BY CASE WHEN f.vote = 'unhelpful' THEN 0 WHEN f.outcome = 'abstained' THEN 1
                  WHEN t.low_score THEN 2 ELSE 3 END, md5(t.answer_id::text)
    LIMIT 20
)
"""


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["pass", "fail"]
    failure_category: FailureCategory | None = None

    @model_validator(mode="after")
    def check_category(self):
        if (self.outcome == "fail") != (self.failure_category is not None):
            raise ValueError("Failure judgments require one category")
        return self


def capture_enabled() -> bool:
    return os.getenv("TRACE_REVIEW_ENABLED", "").lower() in {"1", "true"}


def review_text(text: str, limit: int) -> str:
    clean = SECRETS.sub("[SECRET]", text)
    clean = EMAIL.sub("[EMAIL]", clean)
    clean = CARD.sub(lambda match: "[CARD]" if _luhn_valid(match.group()) else match.group(), clean)
    clean = re.sub(r"\[CARD_\*{4}\d{4}\]", "[CARD]", mask_pii(clean).text)
    return clean.replace("\x00", "")[:limit]


def capture(connection, answer_id, question, result) -> None:
    # Research citations contain article metadata instead of numbered passages.
    sources = [s for s in result["sources"] if "number" in s and "content" in s]
    evidence = [
        {"number": source["number"], "text": review_text(source["content"], 2400)}
        for source in sources[:7]
    ]
    # Neither provider drafts nor raw browser text are included.
    with connection.transaction():
        connection.execute(
            """
            INSERT INTO trace_review (answer_id, question, answer, evidence, low_score, tenant_id)
            SELECT answer_id, %s, %s, %s, %s, tenant_id
            FROM answer_feedback WHERE answer_id = %s
            """,
            (
                review_text(question, 1000),
                review_text(result["answer"], 4000),
                Jsonb(evidence),
                not sources or max(source["score"] for source in sources) < LOW_SCORE,
                answer_id,
            ),
        )


REVIEW_SCOPE = "AND t.tenant_id = %s AND f.persona IN ('guest', %s)"


def list_sample(connection, region, tenant_id=DEFAULT_TENANT):
    with connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            SAMPLE.format(scope=REVIEW_SCOPE)
            + """
            SELECT t.answer_id, f.persona, f.outcome, f.vote, t.low_score, t.question,
                   t.answer, t.evidence, t.created_at, t.expires_at, t.judgment, t.failure_category
            FROM sample s JOIN trace_review t USING (answer_id)
                          JOIN answer_feedback f USING (answer_id)
            ORDER BY CASE WHEN f.vote = 'unhelpful' THEN 0 WHEN f.outcome = 'abstained' THEN 1
                          WHEN t.low_score THEN 2 ELSE 3 END, md5(t.answer_id::text)
            """,
            (tenant_id, region),
        ).fetchall()


def set_judgment(connection, region, answer_id, judgment, tenant_id=DEFAULT_TENANT):
    with connection.transaction():
        return connection.execute(
            SAMPLE.format(scope=REVIEW_SCOPE)
            + """
            UPDATE trace_review t
            SET judgment = %s, failure_category = %s, judged_at = now()
            FROM sample s
            WHERE t.answer_id = s.answer_id AND t.answer_id = %s
              AND t.expires_at > now()
            RETURNING t.answer_id
            """,
            (tenant_id, region, judgment.outcome, judgment.failure_category, answer_id),
        ).fetchone()


def judgment_metrics() -> bytes:
    """Scrape only fixed categories and aggregate judgments from the current sample."""
    registry = CollectorRegistry()
    available = Gauge(
        "nimbus_trace_review_available", "Review metrics source available.", registry=registry
    )
    try:
        with psycopg.connect(
            database_url(), connect_timeout=2, options="-c statement_timeout=2000"
        ) as connection:
            rows = connection.execute(
                SAMPLE.format(scope="")
                + """
                SELECT judgment, failure_category, count(*)
                FROM sample JOIN trace_review USING (answer_id)
                WHERE judgment IS NOT NULL GROUP BY judgment, failure_category
                """
            ).fetchall()
    except (psycopg.Error, RuntimeError, ValueError):
        return generate_latest(registry)
    available.set(1)
    counts = {(outcome, category): count for outcome, category, count in rows}
    outcomes = Gauge(
        "nimbus_trace_review_judged",
        "Judged answers in the rolling seven-day sample.",
        ("outcome",),
        registry=registry,
    )
    for outcome in ("pass", "fail"):
        outcomes.labels(outcome).set(
            sum(count for (label, _), count in counts.items() if label == outcome)
        )
    failures = Gauge(
        "nimbus_trace_review_failures",
        "Judged failures in the rolling seven-day sample.",
        ("category",),
        registry=registry,
    )
    for category in get_args(FailureCategory):
        failures.labels(category).set(counts.get(("fail", category), 0))
    return generate_latest(registry)
