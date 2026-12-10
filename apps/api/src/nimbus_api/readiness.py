"""Bounded dependency checks that do not generate answers."""

import json
from urllib.request import Request, urlopen

import psycopg
from psycopg.types.json import Jsonb
from redis.exceptions import RedisError

from nimbus_api.config import database_url
from nimbus_api.dense import DenseUnavailable, model_spec
from nimbus_api.llm import ChatLLM
from nimbus_api.rate_limit import get_rate_store, rate_budget


def dense_model_ready():
    try:
        return model_spec(timeout=2)
    except DenseUnavailable:
        return None


def database_ready(spec):
    try:
        with psycopg.connect(
            database_url(), connect_timeout=2, options="-c statement_timeout=2000"
        ) as connection:
            row = connection.execute(
                """
                SELECT to_regclass('answer_feedback') IS NOT NULL,
                       count(*) FILTER (WHERE d.audience = 'public' AND d.region = 'global') > 0,
                       coalesce(bool_and(c.embedding IS NOT NULL
                                 AND c.embedding_spec IS NOT DISTINCT FROM %s), false)
                FROM chunks c JOIN documents d ON d.id = c.document_id
                WHERE NOT c.flagged
                """,
                (Jsonb(spec),),
            ).fetchone()
        return bool(row[0]), bool(spec and row[1] and row[2])
    except (psycopg.Error, RuntimeError, ValueError):
        return False, False


def rate_store_ready() -> bool:
    try:
        rate_budget(False)
        rate_budget(True)
        return bool(get_rate_store().ping())
    except (RedisError, ValueError):
        return False


def answer_model_ready(llm: ChatLLM) -> bool:
    try:
        headers = {"Authorization": f"Bearer {llm.api_key}"} if llm.api_key else {}
        with urlopen(Request(llm.base_url + "/models", headers=headers), timeout=2) as response:
            models = json.load(response)["data"]
        return any(item.get("id") == llm.model for item in models if isinstance(item, dict))
    except (OSError, ValueError, KeyError, TypeError):
        return False
