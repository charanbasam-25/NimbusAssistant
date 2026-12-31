"""Record one masked output and the original timing per prompt, snapshot and question."""

import hashlib
import json
from time import perf_counter

from nimbus_api.llm import ChatServiceError
from nimbus_api.pii import mask_pii
from nimbus_api.query_rewrite import PROMPTS, generate, prompt, router_model
from run_retrieval_v2 import ROOT

CACHE = ROOT / "evals/reports/m5-5a-rewrite-cache/outputs.jsonl"
MODEL = "gpt-4.1-mini-2025-04-14"
NANO = "gpt-4.1-nano-2025-04-14"


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class RewriteCache:
    def __init__(self, path=CACHE, *, model=None, max_tokens=96):
        self.path = path
        self.llm = router_model()
        if model is not None:
            self.llm.model = model
        if self.llm.model not in (MODEL, NANO, "gpt-5.4-mini-2026-03-17", "gpt-5.4-2026-03-05"):
            raise ValueError("Unsupported rewrite snapshot")
        if max_tokens < 1:
            raise ValueError("Expected a positive token cap")
        self.max_tokens = max_tokens
        self.rows = {}
        if path.exists():
            for line in path.read_text().splitlines():
                row = json.loads(line)
                self.rows[row["key"]] = row

    def get(self, query, kind, *, live=False):
        query = mask_pii(query).text
        version = PROMPTS[kind]
        parts = [version, digest(prompt(kind)), self.llm.model, query]
        if self.max_tokens != 96:
            parts.append(self.max_tokens)
        key = digest(json.dumps(parts))
        if live or key not in self.rows:
            start = perf_counter()
            try:
                output = mask_pii(
                    generate(self.llm, query, kind, hyde_max_tokens=self.max_tokens)
                ).text
                error = None
            except ChatServiceError as exc:
                output = ""
                error = str(exc)
                if not self.llm.usage:
                    raise
            row = {
                "key": key,
                "prompt": version,
                "prompt_sha256": digest(prompt(kind)),
                "model": self.llm.model,
                "max_tokens": self.max_tokens if kind == "hyde" else 48,
                "finish_reason": self.llm.finish_reason,
                "question_sha256": digest(query),
                "output": output,
                "error": error,
                "usage": self.llm.usage,
                "rewrite_ms": (perf_counter() - start) * 1000,
            }
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as target:
                target.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.rows[key] = row
        return self.rows[key]
