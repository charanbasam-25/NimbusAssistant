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
    llm.model = os.getenv("ROUTER_MODEL") or llm.model
    return llm


def generate(llm, query, kind, *, hyde_max_tokens=96):
    messages = [
        {"role": "system", "content": prompt(kind)},
        {"role": "user", "content": mask_pii(query).text},
    ]
    return llm.chat(messages, max_tokens=hyde_max_tokens if kind == "hyde" else 48)


def rewrite_query(query, mode, *, generator=None, settings=None):
    if mode == "none":
        return query
    original = mask_pii(query).text
    kind = "hyde" if mode == "hyde" else "rewrite"
    try:
        if generator:
            text = generator(original, kind)
        else:
            llm = router_model()
            cap = 96
            if kind == "hyde" and settings is not None:
                llm.model = settings.hyde_model or llm.model
                cap = settings.hyde_max_tokens
            text = generate(llm, original, kind, hyde_max_tokens=cap)
    except ChatServiceError:
        return original
    if not text or len(text.splitlines()) != 1:
        return original
    return mask_pii(text.strip()).text or original
