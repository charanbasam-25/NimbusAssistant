"""Shared prompt provenance, metering and rewrite checks for Wix router replays."""

import json
from collections import Counter
from functools import partial
from hashlib import sha256

from nimbus_api.agent.router import PROMPTS
from nimbus_api.llm import chat_with_span
from run_ticket_tasks import MeteredModel, rate

REWRITE_KEYS = ("has_any", "has_all", "has_none")


def speculation_summary(rows):
    counts = Counter(row.get("speculative") for row in rows)
    return {
        "speculative_counts": {key: counts[key] for key in ("used", "discarded", "skipped")},
        "wasted_answer_tokens": sum(row.get("wasted_answer_tokens", 0) for row in rows),
    }


def prompt_metadata(version):
    return {
        "prompt_version": version,
        "prompt_sha256": sha256(PROMPTS[version].read_bytes()).hexdigest(),
    }


class RouterMeter(MeteredModel):
    """Match ChatLLM's signature so only actual model calls are metered."""

    history_empty = None

    def chat(self, messages, *, max_tokens=None, span_name="llm"):
        self.history_empty = not json.loads(messages[-1]["content"])["recent_turns"]
        chat = partial(chat_with_span, self.client, span_name=span_name)
        return self._call(chat, messages, max_tokens=max_tokens)


def contains(text, phrases):
    folded = text.casefold()
    return [phrase.casefold() in folded for phrase in phrases]


def rewrite_checks(expected, query):
    checks = {}
    for key in REWRITE_KEYS:
        if key not in expected:
            continue
        hits = contains(query or "", expected[key])
        checks[key] = all(hits) if key == "has_all" else any(hits)
        if key == "has_none":
            checks[key] = not checks[key]
    return checks


def rewrite_accuracy(turns):
    scores = []
    for turn in turns:
        checks = [turn["checks"][key] for key in REWRITE_KEYS if key in turn["checks"]]
        if checks:
            scores.append(all(checks))
    return rate(scores)
