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


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class RewriteCache:
    def __init__(self, path=CACHE):
        self.path = path
        self.llm = router_model()
        if self.llm.model != MODEL:
            raise ValueError("Router snapshot changed")
        self.rows = {}
        if path.exists():
            for line in path.read_text().splitlines():
                row = json.loads(line)
                self.rows[row["key"]] = row

    def get(self, query, kind):
        query = mask_pii(query).text
        version = PROMPTS[kind]
        key = digest(json.dumps([version, digest(prompt(kind)), self.llm.model, query]))
        if key not in self.rows:
            start = perf_counter()
            try:
                output = mask_pii(generate(self.llm, query, kind)).text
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
