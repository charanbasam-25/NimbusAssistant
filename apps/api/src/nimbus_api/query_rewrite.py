"""Optional query expansion. Only the masked question goes to the chat model."""

import os
from functools import lru_cache

from nimbus_api.config import REPOSITORY_ROOT
from nimbus_api.llm import ChatLLM, ChatServiceError
from nimbus_api.pii import mask_pii

PROMPTS = {"rewrite": "query-rewrite.v1.md", "hyde": "hyde.v1.md"}


@lru_cache(maxsize=2)
def prompt(kind):
    return (REPOSITORY_ROOT / "prompts" / PROMPTS[kind]).read_text(encoding="utf-8").strip()


def router_model():
    llm = ChatLLM.from_env()
    llm.model = os.getenv("ROUTER_MODEL", llm.model)
    return llm


def generate(llm, query, kind):
    messages = [
        {"role": "system", "content": prompt(kind)},
        {"role": "user", "content": mask_pii(query).text},
    ]
    return llm.chat(messages, max_tokens=96 if kind == "hyde" else 48)


def rewrite_query(query, mode, *, generator=None):
    if mode == "none":
        return query
    original = mask_pii(query).text
    kind = "hyde" if mode == "hyde" else "rewrite"
    try:
        text = generator(original, kind) if generator else generate(router_model(), original, kind)
    except ChatServiceError:
        return original
    if not text or len(text.splitlines()) != 1:
        return original
    return mask_pii(text.strip()).text or original
