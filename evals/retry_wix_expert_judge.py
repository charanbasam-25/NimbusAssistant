"""Re-grade only invalid Wix expert verdicts with constrained JSON output."""

import argparse
import json
from collections import Counter
from functools import partial
from pathlib import Path

from nimbus_api.llm import ChatLLM
from run_judge_calibration import judge
from run_wix_answers_v2 import collect, local_judge_spec, read_rows

FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "wix_faithfulness_claims",
        "schema": {
            "type": "object",
            "properties": {
                "claims": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "claim": {
                                "type": "string",
                                "minLength": 1,
                                "maxLength": 240,
                            },
                            "status": {"enum": ["supported", "unsupported"]},
                            "reason": {
                                "type": "string",
                                "minLength": 1,
                                "maxLength": 240,
                            },
                        },
                        "required": ["claim", "status", "reason"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["claims"],
            "additionalProperties": False,
        },
    },
}


class CompactChatLLM(ChatLLM):
    def chat(self, messages, *, max_tokens=None):
        system, user = messages
        compact = {
            **system,
            "content": system["content"]
            + (
                " Use at most twelve words for each claim and twelve for its reason. "
                "List each distinct material claim once. Close the JSON array when all "
                "distinct claims are audited."
            ),
        }
        return super().chat([compact, user], max_tokens=max_tokens)


def retry(row, *, model, url, max_tokens=1536, compact=False):
    client = CompactChatLLM if compact else ChatLLM
    llm = client(
        model, url, "", timeout=360, max_tokens=max_tokens, response_format=FORMAT
    )
    payload = {
        "question": row["query"],
        "answer": row["answer"],
        "passages": [
            {"number": hit["number"], "text": hit["text"]} for hit in row["passages"]
        ],
    }
    try:
        label, reason = judge(llm, payload)
    except (ValueError, RuntimeError):
        label, reason = "invalid", "Structured retry returned no usable verdict"
    return {
        "question_id": row["question_id"],
        "judge_label": label,
        "judge_reason": reason,
        "judge_usage": llm.usage,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace_dir", type=Path)
    parser.add_argument("--judge-port", type=int, default=11435)
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.judge_port}/v1"
    run = json.loads((args.trace_dir / "run.json").read_bytes())
    scorer = run["judge"]
    model = scorer["model"]
    if local_judge_spec(model, url) != scorer:
        raise ValueError("Judge differs from the original pinned judge")
    answers = read_rows(args.trace_dir / "answers.jsonl")
    original = read_rows(args.trace_dir / "judge.jsonl")
    if len(answers) != 200 or answers.keys() != original.keys():
        raise ValueError("Expected the complete expert answer and verdict checkpoints")
    pending = [
        (key, answers[key])
        for key, row in original.items()
        if row["judge_label"] == "invalid"
    ]
    if len(pending) != 43:
        raise ValueError("Expected exactly 43 original invalid verdicts")
    retries = collect(
        args.trace_dir / "judge-structured-claims-retry.jsonl",
        pending,
        partial(retry, model=model, url=url),
        workers=4,
    )
    truncated = [
        (row["question_id"], answers[row["question_id"]])
        for row in retries
        if row["judge_label"] == "invalid"
        and row["judge_usage"].get("completion_tokens") == 1536
    ]
    if truncated:
        recovered = collect(
            args.trace_dir / "judge-structured-extended-retry.jsonl",
            truncated,
            partial(retry, model=model, url=url, max_tokens=3072),
            workers=2,
        )
        overrides = {row["question_id"]: row for row in recovered}
        retries = [overrides.get(row["question_id"], row) for row in retries]
    remaining = [
        (row["question_id"], answers[row["question_id"]])
        for row in retries
        if row["judge_label"] == "invalid"
    ]
    if remaining:
        compact_retries = collect(
            args.trace_dir / "judge-structured-compact-retry.jsonl",
            remaining,
            partial(retry, model=model, url=url, compact=True),
            workers=2,
        )
        overrides = {row["question_id"]: row for row in compact_retries}
        retries = [overrides.get(row["question_id"], row) for row in retries]
    print(dict(Counter(row["judge_label"] for row in retries)), flush=True)


if __name__ == "__main__":
    main()
