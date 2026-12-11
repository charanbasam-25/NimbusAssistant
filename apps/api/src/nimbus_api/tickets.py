"""Catalog validation, private Redis drafts and explicit ticket submission."""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal
from uuid import UUID, uuid4

import yaml
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator
from redis.exceptions import RedisError

from nimbus_api.config import REPOSITORY_ROOT
from nimbus_api.pii import CARD, SECRET, _luhn_valid

DRAFT_TTL_SECONDS = 1800
MAX_FOLLOW_UPS = 2
GENERIC_APP_NAMES = frozenset(
    {
        "app",
        "application",
        "the app",
        "my app",
        "our app",
        "service",
        "the service",
        "my service",
        "staging",
        "production",
        "development",
        "prod",
        "dev",
        "test",
        "deployment",
        "deploy",
        "unknown",
        "not sure",
        "n/a",
        "na",
        "none",
        "i don't know",
        "i don’t know",
    }
)
FOLLOW_UP_TEXT = {
    "subject": "What short subject should we use for this ticket?",
    "description": "What happened, and what would you like support to do?",
    "app_name": "Which app is affected?",
    "invoice_number": "What is the invoice number?",
}
SECRET_BLOCK = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\beyJ[\w-]+\.[\w-]+\.[\w-]+\b"
    r"|\bauthorization\s*:\s*bearer\s+\S+"
    r"|\b(?:password|api[_ -]?key|access[_ -]?token)\b[\"']?\s*[:=]\s*\S+",
    re.IGNORECASE,
)
REPLACE_DRAFT = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
return redis.call('SET', KEYS[1], ARGV[2], 'XX', 'KEEPTTL') and 1 or 0
"""
TICKET_COLUMNS = (
    "id, region, topic_id, queue, subject, category, body, fields, status, submitted_at"
)


class DraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic_id: str = Field(max_length=64)
    fields: dict[str, str] = Field(default_factory=dict)


class DraftEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: UUID
    fields: dict[str, str]


class FollowUpReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: UUID
    value: str = Field(min_length=1, max_length=2000)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: Literal[True]
    revision: UUID

    @field_validator("confirm", mode="before")
    @classmethod
    def require_explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError("Confirmation must be true")
        return value


@dataclass(frozen=True)
class TicketOwner:
    user_id: UUID
    region: str
    email: str


@lru_cache(maxsize=1)
def catalog():
    data = yaml.safe_load(
        (REPOSITORY_ROOT / "data/tickets/topics.yaml").read_text(encoding="utf-8")
    )
    return data, {entry["id"]: entry for entry in data["topics"]}


def get_topic(topic_id):
    topic = catalog()[1].get(topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Unknown ticket topic")
    return topic


def editable_fields(topic):
    return catalog()[0]["base_fields"] + topic["fields"]


def reject_sensitive_text(value):
    if (
        SECRET.search(value)
        or SECRET_BLOCK.search(value)
        or any(_luhn_valid(match.group()) for match in CARD.finditer(value))
    ):
        raise HTTPException(status_code=422, detail="Please don't include card numbers or keys.")


def validated_fields(topic, fields, *, complete=False):
    rules = {field["name"]: field for field in editable_fields(topic)}
    if fields.keys() - rules.keys():
        raise HTTPException(status_code=422, detail="Only editable catalog fields are accepted")
    cleaned = {}
    for name, value in fields.items():
        reject_sensitive_text(value)
        value = value.strip()
        if not value:
            continue
        rule = rules[name]
        if "max_length" in rule and len(value) > rule["max_length"]:
            raise HTTPException(status_code=422, detail=f"Field {name} exceeds its maximum length")
        if name == "app_name" and generic_app_name(value):
            raise HTTPException(status_code=422, detail="Enter the affected app name.")
        if rule["type"] == "select" and value not in rule["options"]:
            raise HTTPException(status_code=422, detail=f"Invalid option for {name}")
        cleaned[name] = value
    missing = [name for name, rule in rules.items() if rule["required"] and name not in cleaned]
    if complete and missing:
        raise HTTPException(status_code=422, detail={"missing_fields": missing})
    return cleaned, missing


def generic_app_name(value):
    name = " ".join(value.casefold().strip(" .!?'\"\t").split())
    return (
        name in GENERIC_APP_NAMES
        or re.fullmatch(
            r"(?:staging|production|development|prod|dev|test|unknown) (?:app|application|service|deployment|environment)",
            name,
        )
        is not None
    )


def editable_draft_values(draft):
    # Drafts created before validation was tightened must remain editable.
    fields = draft["fields"]
    if generic_app_name(fields.get("app_name", "")):
        return {name: value for name, value in fields.items() if name != "app_name"}
    return fields


def public_draft(draft_id, draft, owner):
    fields, missing = validated_fields(get_topic(draft["topic_id"]), editable_draft_values(draft))
    result = {
        "id": draft_id,
        "revision": draft["revision"],
        "topic_id": draft["topic_id"],
        "fields": fields,
        "locked": {"region": owner.region, "email": owner.email},
        "missing_fields": missing,
        "status": "confirming" if draft["frozen"] else "draft",
    }
    if "follow_ups" in draft:
        result["next_question"] = next_question(draft, missing)
    return result


def next_question(draft, missing):
    if draft["frozen"] or draft.get("follow_ups", MAX_FOLLOW_UPS) >= MAX_FOLLOW_UPS or not missing:
        return None
    field = next((name for name in missing if name not in {"subject", "description"}), missing[0])
    label = field.replace("_", " ")
    return {"field": field, "text": FOLLOW_UP_TEXT.get(field, f"What is the {label}?")}


def draft_key(owner, draft_id):
    return f"nimbus:ticket-draft:v1:{owner.region}:{owner.user_id}:{draft_id}"


def draft_store_call(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except RedisError as error:
        raise HTTPException(
            status_code=503, detail="Ticket drafts are temporarily unavailable"
        ) from error


def create_draft(store, owner, request, *, assisted=False):
    fields, _ = validated_fields(get_topic(request.topic_id), request.fields)
    draft_id = uuid4()
    draft = {
        "topic_id": request.topic_id,
        "revision": str(uuid4()),
        "fields": fields,
        "frozen": False,
    }
    if assisted:
        draft["follow_ups"] = 0
    saved = draft_store_call(
        store.set, draft_key(owner, draft_id), json.dumps(draft), ex=DRAFT_TTL_SECONDS, nx=True
    )
    if not saved:
        raise HTTPException(status_code=503, detail="Could not create ticket draft")
    return public_draft(draft_id, draft, owner)


def load_draft(store, owner, draft_id):
    raw = draft_store_call(store.get, draft_key(owner, draft_id))
    if raw is None:
        raise HTTPException(status_code=404, detail="Ticket draft not found")
    return raw, json.loads(raw)


def discard_submitted_draft(store, owner, draft_id):
    # The database has committed. If Redis is down, the draft expires on its own.
    try:
        store.delete(draft_key(owner, draft_id))
    except RedisError:
        pass


def replace_draft(store, owner, draft_id, raw, draft):
    replaced = draft_store_call(
        store.eval, REPLACE_DRAFT, 1, draft_key(owner, draft_id), raw, json.dumps(draft)
    )
    if not replaced:
        raise HTTPException(status_code=409, detail="Ticket draft changed or expired")


def edit_draft(store, owner, draft_id, request):
    raw, draft = load_draft(store, owner, draft_id)
    if draft["revision"] != str(request.revision) or draft["frozen"]:
        raise HTTPException(status_code=409, detail="Ticket draft changed or is being submitted")
    fields, _ = validated_fields(get_topic(draft["topic_id"]), request.fields)
    draft.update(fields=fields, revision=str(uuid4()))
    replace_draft(store, owner, draft_id, raw, draft)
    return public_draft(draft_id, draft, owner)


def reply_to_follow_up(store, owner, draft_id, request):
    raw, draft = load_draft(store, owner, draft_id)
    if draft["revision"] != str(request.revision) or draft["frozen"]:
        raise HTTPException(status_code=409, detail="Ticket draft changed or is being submitted")
    topic = get_topic(draft["topic_id"])
    stored_fields = editable_draft_values(draft)
    _, missing = validated_fields(topic, stored_fields)
    question = next_question(draft, missing)
    if question is None:
        raise HTTPException(status_code=409, detail="No follow-up is pending")
    field = question["field"]
    fields, _ = validated_fields(topic, {**stored_fields, field: request.value})
    if field not in fields:
        raise HTTPException(status_code=422, detail="Enter an answer or continue in the form.")
    draft.update(fields=fields, revision=str(uuid4()), follow_ups=draft["follow_ups"] + 1)
    replace_draft(store, owner, draft_id, raw, draft)
    return public_draft(draft_id, draft, owner)


def my_tickets(connection, owner):
    with connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            f"SELECT {TICKET_COLUMNS} FROM tickets WHERE owner_user_id = %s AND region = %s "
            "ORDER BY created_at DESC, id DESC LIMIT 50",
            (owner.user_id, owner.region),
        ).fetchall()


def submitted_ticket(connection, owner, draft_id):
    with connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            f"SELECT {TICKET_COLUMNS} FROM tickets WHERE id = %s AND owner_user_id = %s "
            "AND region = %s AND submitted_at IS NOT NULL",
            (draft_id, owner.user_id, owner.region),
        ).fetchone()


def confirm_draft(connection, store, owner, draft_id, revision):
    existing = submitted_ticket(connection, owner, draft_id)
    if existing is not None:
        return existing
    try:
        raw, draft = load_draft(store, owner, draft_id)
    except HTTPException as error:
        if error.status_code == 404:
            existing = submitted_ticket(connection, owner, draft_id)
            if existing is not None:
                return existing
        raise
    if draft["revision"] != str(revision):
        raise HTTPException(
            status_code=409, detail="Ticket draft changed. Review it before confirming."
        )
    topic = get_topic(draft["topic_id"])
    fields, _ = validated_fields(topic, draft["fields"], complete=True)
    if not draft["frozen"]:
        # A successful freeze prevents edits from racing a reviewed submission.
        draft["frozen"] = True
        replace_draft(store, owner, draft_id, raw, draft)
    queue = f"{topic['queue']}-{owner.region}" if topic.get("queue_per_region") else topic["queue"]
    connection.execute(
        """
        INSERT INTO tickets (id, owner_user_id, region, subject, category, body,
                             status, submitted_at, topic_id, queue, fields)
        SELECT %s, id, home_region, %s, %s, %s, 'submitted', now(), %s, %s, %s
        FROM users WHERE id = %s AND home_region = %s FOR SHARE
        ON CONFLICT (id) DO NOTHING
        """,
        (
            draft_id,
            fields.pop("subject"),
            topic["category"],
            fields.pop("description"),
            topic["id"],
            queue,
            Jsonb(fields),
            owner.user_id,
            owner.region,
        ),
    )
    ticket = submitted_ticket(connection, owner, draft_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket draft not found")
    return ticket
