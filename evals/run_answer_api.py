"""Run the serving path on frozen React or synthetic policy questions and save private traces."""

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from nimbus_api import main as api
from nimbus_api.auth import TokenSettings, generate_keypair, issue_token
from run_access import build_cases
from validate_real_datasets import read_jsonl, validate_datasets

ROOT = Path(__file__).resolve().parents[1]
V1_ANSWER_MAX_TOKENS = 240


def v1_checked_answer(llm, query, passages, persona, prompt, max_tokens):
    """Keep the frozen serving evaluation independent of live tenant budgets."""
    return api.checked_answer(
        llm, query, passages, persona, prompt, max_tokens=V1_ANSWER_MAX_TOKENS
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    suites = parser.add_mutually_exclusive_group()
    suites.add_argument(
        "--nimbus",
        action="store_true",
        help="use the manifest and signed local test personas",
    )
    suites.add_argument("--fresh", action="store_true", help="use the frozen nine-question pilot")
    suites.add_argument("--dataset", type=Path, help="use a frozen mixed-persona question set")
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
    args = parser.parse_args()
    datasets = ROOT / "evals/datasets"
    headers = {"guest": {}}
    if args.nimbus:
        manifest = json.loads((ROOT / "data/synthetic/manifest.json").read_text())
        names = {
            d["question"]: d["pair"] or d["id"] for d in manifest["documents"] if d["question"]
        }
        rows = [
            {**case, "id": f"{names[case['query']]}-{case['persona']}"}
            for case in build_cases(manifest["documents"])
        ]
    elif args.dataset:
        rows = read_jsonl(args.dataset)
        if (
            not rows
            or len({row["id"] for row in rows}) != len(rows)
            or any(row["persona"] not in {"guest", "R1", "R2"} for row in rows)
        ):
            parser.error("expected unique question IDs and guest, R1 or R2 personas")
    elif args.fresh:
        rows = read_jsonl(datasets / "react-fresh-09.jsonl")
    else:
        positive = datasets / "retrieval_assistant.jsonl"
        negative = datasets / "unanswerable_assistant.jsonl"
        validate_datasets(positive, negative, assistant_reviewed=True)
        rows = read_jsonl(positive) + read_jsonl(negative)
    folder = ROOT / "evals/traces"
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / f"answer-api-{uuid4().hex}.jsonl"
    print(f"Private trace: {target}", flush=True)
    with (
        ExitStack() as stack,
        TestClient(api.app) as client,
        open(
            target,
            "x",
            encoding="utf-8",
            opener=lambda path, flags: os.open(path, flags, 0o600),
        ) as stream,
    ):
        stack.enter_context(patch.object(api, "checked_answer", v1_checked_answer))
        if any(row["persona"] != "guest" for row in rows):
            private_key, public_key = generate_keypair()
            settings = TokenSettings(private_key_pem=private_key, public_key_pem=public_key)
            stack.enter_context(patch.object(api, "get_token_settings", return_value=settings))
            for region in ("R1", "R2"):
                token = issue_token(settings, f"fixture-{region}", "user", region)
                headers[region] = {"Authorization": f"Bearer {token}"}

        def run_case(row):
            start = perf_counter()
            response = client.post(
                "/v1/answers",
                json={"query": row["query"]},
                headers=headers[row["persona"]],
            )
            if response.is_error:
                raise RuntimeError(f"{row['id']}: HTTP {response.status_code}: {response.text}")
            elapsed = round((perf_counter() - start) * 1000)
            return {
                "id": row["id"],
                "query": row["query"],
                "latency_ms": elapsed,
                **response.json(),
            }

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for result in pool.map(run_case, rows):
                stream.write(json.dumps(result, ensure_ascii=False) + "\n")
                stream.flush()
                print(result["id"], result["status"], result["latency_ms"], flush=True)


if __name__ == "__main__":
    main()
