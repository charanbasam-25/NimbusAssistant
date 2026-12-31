"""Compare direct and agentic answer graphs on pinned WixQA cohorts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from collections import Counter
from collections.abc import Callable
from contextlib import nullcontext
from copy import copy
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path
from statistics import fmean
from time import perf_counter
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api/src"))

from router_eval import speculation_summary


def passage_path(path: Path) -> Path:
    traces = ROOT / "evals/traces"
    resolved = path.resolve()
    if traces.resolve() != traces or not resolved.is_relative_to(traces) or resolved == traces:
        raise ValueError("--save-passages must be a file under evals/traces/")
    if resolved.exists() and (not resolved.is_file() or resolved.stat().st_nlink != 1):
        raise ValueError("--save-passages requires a regular, unshared file")
    return resolved


def private_stream(path, resume):
    path = passage_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | (os.O_APPEND if resume else os.O_TRUNC)
    fd = os.open(path, flags, 0o600)
    os.fchmod(fd, 0o600)
    return os.fdopen(fd, "a", encoding="utf-8")


def check_trace_resume(path, out, modes):
    def read(file):
        return list(map(json.loads, file.read_text().splitlines())) if file.exists() else []

    saved = {(row["mode"], row["id"]): row for row in read(path)}
    for mode in modes:
        public = {row["id"]: row for row in read(out / f"{mode}.jsonl")}
        private = {key: row for (name, key), row in saved.items() if name == mode}
        if public.keys() != private.keys() or any(
            public[key][field] != private[key][field]
            for key in public
            for field in ("answer", "status")
        ):
            raise ValueError("Resume requires matching answer and passage files")


@dataclass(frozen=True)
class Case:
    id: str
    question: str
    gold_ids: tuple[str, ...]
    answerable: bool


def verify_holdout(path: Path, lock_path: Path) -> list[Case]:
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != lock["sha256"]:
        raise ValueError("Holdout fixture sha256 does not match lock")
    rows = [json.loads(line) for line in payload.splitlines() if line.strip()]
    if len(rows) != lock["cases"]:
        raise ValueError("Holdout fixture case count does not match lock")
    return [
        Case(
            row["case"],
            row["question"],
            tuple(item["id"] for item in row["evidence"]),
            row["answerable"],
        )
        for row in rows
    ]


def load_cohort(cohort: str, root: Path = ROOT) -> list[Case]:
    if cohort == "holdout-v2":
        return verify_holdout(
            root / "evals/fixtures/wix-holdout-v2.jsonl",
            root / "evals/fixtures/wix-holdout-v2.lock.json",
        )
    if cohort not in {"simulated", "expert"}:
        raise ValueError(f"unknown cohort: {cohort}")
    from run_retrieval_v2 import load_cases

    _, _, _, _, cases = load_cases(root, cohort)
    return [Case(item.row_id, item.question, item.gold_ids, item.answerable) for item in cases]


def bootstrap_ci(
    values: list[float], *, seed: int = 7, resamples: int = 2000
) -> list[float | None]:
    if not values:
        return [None, None]
    rng = random.Random(seed)
    means = sorted(fmean(rng.choice(values) for _ in values) for _ in range(resamples))
    return [means[int(0.025 * resamples)], means[min(resamples - 1, int(0.975 * resamples))]]


def summarize(
    rows: list[dict[str, Any]], mode: str, prompt_rate: float = 0, completion_rate: float = 0
) -> dict[str, Any]:
    statuses = Counter(row.get("status", "error") for row in rows)
    any_hits, all_hits, context_hits = [], [], []
    for row in rows:
        gold, cited = set(row.get("gold_ids", [])), set(row.get("cited_ids", []))
        if gold:
            any_hits.append(bool(gold & cited))
            all_hits.append(gold <= cited)
            evidence_key = "evidence_ids" if mode == "agentic" else "context_ids"
            context_hits.append(bool(gold & set(row.get(evidence_key, []))))
    prompt = sum(int(r.get("prompt_tokens", 0)) for r in rows)
    completion = sum(int(r.get("completion_tokens", 0)) for r in rows)
    paths = Counter(r.get("answer_path") for r in rows if r.get("status") == "answered")
    latencies = sorted(float(r.get("latency_ms", 0)) for r in rows)
    percentile = lambda p: (
        latencies[min(len(latencies) - 1, max(0, int((len(latencies) - 1) * p)))]
        if latencies
        else None
    )
    result = {
        "mode": mode,
        "questions": len(rows),
        "status_counts": dict(statuses),
        "any_gold_cited": fmean(any_hits) if any_hits else None,
        "all_gold_cited": fmean(all_hits) if all_hits else None,
        ("gold_in_evidence" if mode == "agentic" else "gold_in_context"): fmean(context_hits)
        if context_hits
        else None,
        "mean_steps": fmean([float(r.get("steps", 0)) for r in rows]) if rows else 0,
        "mean_tool_calls": fmean([float(r.get("tool_calls", 0)) for r in rows]) if rows else 0,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
        "estimated_usd": prompt / 1_000_000 * prompt_rate
        + completion / 1_000_000 * completion_rate,
        "p50_latency_ms": percentile(0.50),
        "p95_latency_ms": percentile(0.95),
        "fallback_count": sum(bool(r.get("fallback", False)) for r in rows),
        "answer_path_counts": {name: paths[name] for name in ("direct", "research")},
        "fallback_rate": (sum(bool(r.get("fallback", False)) for r in rows) / len(rows))
        if rows
        else 0,
    }
    declines = [r for r in rows if r["id"] in {f"WXR-{n:02d}" for n in range(13, 17)}]
    if mode == "agentic":
        result.update(speculation_summary(rows))
    if declines:
        result["decline_correctness_wxr_13_16"] = sum(
            r.get("status") != "answered" for r in declines
        ) / len(declines)
    return result


class UsageTracker:
    def __init__(self, llm):
        self.llm = llm
        self.capture = False
        self.messages = []
        self.prompt_tokens = self.completion_tokens = self.steps = self.tool_calls = 0

    @property
    def usage(self):
        return getattr(self.llm, "usage", {}) or {}

    @property
    def model(self):
        return self.llm.model

    @property
    def finish_reason(self):
        return getattr(self.llm, "finish_reason", None)

    def _call(self, method, *args, **kwargs):
        if self.capture:
            self.messages = list(args[0])
        self.steps += 1
        try:
            response = method(*args, **kwargs)
            self.tool_calls += len(getattr(response, "tool_calls", ()))
            return response
        finally:
            self.prompt_tokens += self.usage.get("prompt_tokens", 0)
            self.completion_tokens += self.usage.get("completion_tokens", 0)

    def chat(self, messages, *, max_tokens=None, span_name="llm"):
        from nimbus_api.llm import chat_with_span

        # Match ChatLLM so the router's keyword probe fails before metering starts.
        chat = partial(chat_with_span, self.llm, span_name=span_name)
        return self._call(chat, messages, max_tokens=max_tokens)

    def chat_with_tools(self, *args, **kwargs):
        return self._call(self.llm.chat_with_tools, *args, **kwargs)


def research_passages(messages):
    """Use the tool observations in the final prompt, including its truncation."""
    import re

    passages = []
    for message in messages:
        if message["role"] != "tool" or not message["content"].startswith("<retrieved>"):
            continue
        raw = message["content"][len("<retrieved>") : -len("</retrieved>")]
        try:
            data = json.loads(raw).get("data") or {}
            items = data.get("items", [data])
        except json.JSONDecodeError:
            # The research loop caps the serialized observation at 6000 characters.
            items = []
            for match in re.finditer(r'\{"id": "[^"]+", "source_path": ', raw):
                try:
                    item, _ = json.JSONDecoder().raw_decode(raw, match.start())
                except json.JSONDecodeError:
                    partial = raw[match.start() :]
                    text = re.search(r'"(text|snippet)": "((?:[^"\\]|\\.)*)', partial)
                    if not text:
                        continue
                    try:
                        item = json.loads(partial[: text.end()] + '"}')
                    except json.JSONDecodeError:
                        continue
                items.append(item)
        for item in items:
            content = item.get("snippet") or item.get("text")
            if content and item.get("id"):
                passages.append(
                    {
                        "number": len(passages) + 1,
                        "chunk_id": None,
                        "article_id": item["id"],
                        "source_path": item.get("source_path"),
                        "content": content,
                    }
                )
    return passages


def _ids(items):
    output = []
    for item in items or []:
        if isinstance(item, str):
            output.append(item)
        elif isinstance(item, dict):
            value = (
                item.get("id")
                or item.get("article_id")
                or item.get("document_id")
                or item.get("source_path")
            )
            if value is not None:
                output.append(str(value))
    return list(dict.fromkeys(output))


def _source_paths(items):
    return list(
        dict.fromkeys(
            str(item["source_path"])
            for item in items or []
            if isinstance(item, dict) and item.get("source_path")
        )
    )


def execute_case(
    case: Case,
    mode: str,
    *,
    connection=None,
    llm=None,
    router_llm=None,
    skip_router=False,
    capture=None,
) -> dict[str, Any]:
    from nimbus_api import main
    from nimbus_api.agent.graph import AGENTIC_GRAPH, CASCADE_GRAPH, DIRECT_GRAPH, AnswerContext
    from nimbus_api.answers import citation_references
    from nimbus_api.config import load_tenant_config

    if connection is None:
        import psycopg
        from nimbus_api.config import database_url

        connection = psycopg.connect(database_url())
    if llm is None:
        from nimbus_api.llm import ChatLLM

        llm = ChatLLM.from_env()
    tracked = UsageTracker(llm)
    tracked.capture = capture is not None
    router_tracked = UsageTracker(
        copy(llm) if router_llm is None or router_llm is llm else router_llm
    )
    context_ids: list[str] = []
    config = load_tenant_config("wix")

    def retrieve(conn, query, persona, tenant_id, resolved):
        hits = main.answer_passages(conn, query, persona, tenant_id, resolved)
        context_ids.clear()
        context_ids.extend(_source_paths(hits))
        return hits

    def generate(model, query, hits, *args):
        try:
            return main.checked_answer(model, query, hits, *args)
        finally:
            if capture is not None and model.messages:
                capture.clear()
                capture.extend(
                    {
                        "number": i,
                        **{key: hit[key] for key in ("chunk_id", "source_path", "content")},
                    }
                    for i, hit in enumerate(hits, 1)
                )

    context = AnswerContext(
        case.question,
        {"region": "R1", "tenant_id": "wix"},
        connection,
        tracked,
        main.check_query,
        lambda tenant: config,
        retrieve,
        generate if capture is not None else main.checked_answer,
        router_llm=router_tracked,
    )
    started = perf_counter()
    try:
        if mode == "agentic" and skip_router:
            from types import SimpleNamespace

            from nimbus_api.agent import graph as agent_graph

            original_route_query = agent_graph.route_query
            agent_graph.route_query = lambda *args, **kwargs: SimpleNamespace(
                needs_clarification=False,
                intent="how_to",
                clarification_question=None,
                standalone_query=args[1],
            )
            try:
                state = AGENTIC_GRAPH.invoke({}, context=context)
            finally:
                agent_graph.route_query = original_route_query
        else:
            graph_to_run = {
                "direct": DIRECT_GRAPH,
                "agentic": AGENTIC_GRAPH,
                "cascade": CASCADE_GRAPH,
            }[mode]
            state = graph_to_run.invoke({}, context=context)
        result = state.get("result") or {}
        fallback = bool(result.get("fallback"))
        if (
            result.get("speculative") == "discarded"
            and not result.get("answer_path")
            and not fallback
        ):
            context_ids.clear()
            if capture is not None:
                capture.clear()
        if capture is not None and fallback:
            capture[:] = research_passages(tracked.messages)
        answer = str(result.get("answer") or "")
        sources = result.get("sources") or []
        cited = _source_paths(sources)
        status = result.get("status")
        if not fallback and (mode != "agentic" or result.get("answer_path") == "direct"):
            status = status or {"valid_numbers": "answered", "abstained": "abstained"}.get(
                result.get("citation_status"), "withheld"
            )
            references = citation_references(answer) if status == "answered" else set()
            cited = list(
                dict.fromkeys(
                    str(source["source_path"])
                    for source in sources
                    if str(source.get("number")) in references and source.get("source_path")
                )
            )
        reason = result.get("reason") or ("request declined" if status == "withheld" else None)
        if fallback:
            evidence_sources = result.get("evidence_sources") or []
            evidence = _source_paths(evidence_sources)
            evidence_doc_ids = [str(item) for item in result.get("evidence_ids", [])]
            path_by_id = {
                str(item.get("id")): str(item.get("source_path") or "")
                for item in evidence_sources
                if isinstance(item, dict)
            }
            missing_ids = [item for item in evidence_doc_ids if not path_by_id.get(item)]
            cited_doc_ids = [
                str(item.get("id")) for item in sources if isinstance(item, dict) and item.get("id")
            ]
            cited_doc_ids.extend(
                str(item)
                for item in result.get("cited_document_ids", [])
                if str(item) not in cited_doc_ids
            )
            missing_ids.extend(item for item in cited_doc_ids if not path_by_id.get(item))
            if missing_ids:
                rows = connection.execute(
                    "SELECT id::text, source_path FROM documents WHERE tenant_id = %s AND id = ANY(%s::uuid[])",
                    ("wix", list(dict.fromkeys(missing_ids))),
                ).fetchall()
                path_by_id = {str(doc_id): str(source_path) for doc_id, source_path in rows}
                for doc_id, source_path in path_by_id.items():
                    if doc_id in evidence_doc_ids:
                        evidence.append(source_path)
                    if doc_id in cited_doc_ids:
                        cited.append(source_path)
            evidence = list(dict.fromkeys(evidence))
            cited = list(dict.fromkeys(cited))
        else:
            evidence = context_ids
        return {
            "id": case.id,
            "mode": mode,
            "status": status or "error",
            "intent": state.get("intent"),
            "answer": answer,
            "cited_ids": cited,
            "gold_ids": list(case.gold_ids),
            "evidence_ids": evidence,
            "context_ids": context_ids,
            "reason": reason,
            "cited_document_ids": result.get("cited_document_ids", []),
            "quotes_verified": int(result.get("quotes_verified", 0)),
            "steps": tracked.steps + router_tracked.steps,
            "tool_calls": tracked.tool_calls + router_tracked.tool_calls,
            "prompt_tokens": tracked.prompt_tokens + router_tracked.prompt_tokens,
            "completion_tokens": tracked.completion_tokens + router_tracked.completion_tokens,
            "latency_ms": (perf_counter() - started) * 1000,
            "error_class": None,
            "fallback": fallback,
            "speculative": result.get("speculative", "skipped"),
            "wasted_answer_tokens": result.get("wasted_answer_tokens", 0),
            "answer_path": result.get(
                "answer_path", "direct" if mode != "agentic" and status == "answered" else None
            ),
        }
    except Exception as error:  # noqa: BLE001 — Record failed cases without exposing private errors.
        from fastapi import HTTPException

        status = "declined" if isinstance(error, HTTPException) else "error"
        return {
            "id": case.id,
            "mode": mode,
            "status": status,
            "intent": None,
            "answer": "",
            "cited_ids": [],
            "gold_ids": list(case.gold_ids),
            "evidence_ids": [],
            "context_ids": context_ids,
            "reason": type(error).__name__,
            "steps": tracked.steps + router_tracked.steps,
            "tool_calls": tracked.tool_calls + router_tracked.tool_calls,
            "prompt_tokens": tracked.prompt_tokens + router_tracked.prompt_tokens,
            "completion_tokens": tracked.completion_tokens + router_tracked.completion_tokens,
            "latency_ms": (perf_counter() - started) * 1000,
            "error_class": type(error).__name__,
            "fallback": False,
            "speculative": "skipped",
            "wasted_answer_tokens": 0,
        }
    finally:
        if connection is not None and hasattr(connection, "close"):
            connection.close()


def run(
    cases: list[Case],
    modes: list[str],
    out: Path,
    *,
    resume=False,
    execute: Callable = execute_case,
    prompt_rate=0.0,
    completion_rate=0.0,
    cohort="simulated",
    save_passages=None,
) -> dict[str, Any]:
    if save_passages is not None:
        save_passages = passage_path(save_passages)
        outputs = {"summary.json"} | {
            f"{mode}.{ext}" for mode in modes for ext in ("jsonl", "json", "README.md")
        }
        if any((out / name).resolve() == save_passages for name in outputs):
            raise ValueError("Passage file overlaps the answer output")
        if resume:
            check_trace_resume(save_passages, out, modes)
    out.mkdir(parents=True, exist_ok=True)
    by_mode = {}
    for index, mode in enumerate(modes):
        path = out / f"{mode}.jsonl"
        rows = (
            [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            if resume and path.exists()
            else []
        )
        finished = {row["id"] for row in rows}
        private = (
            private_stream(save_passages, resume or index > 0) if save_passages else nullcontext()
        )
        with private as trace, path.open("a" if resume else "w", encoding="utf-8") as stream:
            for case in cases:
                if case.id in finished:
                    continue
                passages = []
                row = execute(case, mode, capture=passages) if trace else execute(case, mode)
                row.setdefault("id", case.id)
                row.setdefault("mode", mode)
                row.setdefault("gold_ids", list(case.gold_ids))
                row.setdefault("quotes_verified", 0)
                if trace:
                    from nimbus_api.pii import mask_pii

                    for passage in passages:
                        passage["content"] = mask_pii(passage["content"]).text
                    record = {key: row[key] for key in ("id", "mode", "status", "answer")}
                    record.update(question=mask_pii(case.question).text, passages=passages)
                    if any("article_id" in passage for passage in passages):
                        record["cited_article_ids"] = row.get("cited_document_ids", [])
                    trace.write(json.dumps(record, ensure_ascii=False) + "\n")
                    trace.flush()
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                stream.flush()
                rows.append(row)
        summary = summarize(rows, mode, prompt_rate, completion_rate)
        by_mode[mode] = summary
        (out / f"{mode}.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        (out / f"{mode}.README.md").write_text(
            f"# {mode.title()} evaluation\n\n```json\n{json.dumps(summary, indent=2)}\n```\n",
            encoding="utf-8",
        )
    if "agentic" in modes and len(modes) == 2:
        baseline = "direct" if "direct" in modes else "cascade"
        direct = {
            r["id"]: r
            for r in (
                json.loads(line) for line in (out / f"{baseline}.jsonl").read_text().splitlines()
            )
        }
        agentic = {
            r["id"]: r
            for r in (json.loads(line) for line in (out / "agentic.jsonl").read_text().splitlines())
        }
        pairs = [
            float(bool(set(agentic[k].get("cited_ids", [])) & set(agentic[k].get("gold_ids", []))))
            - float(bool(set(direct[k].get("cited_ids", [])) & set(direct[k].get("gold_ids", []))))
            for k in direct.keys() & agentic.keys()
        ]
        by_mode[f"paired_agentic_minus_{baseline}_any_gold_cited"] = {
            "mean_delta": fmean(pairs) if pairs else None,
            "ci95": bootstrap_ci(pairs),
        }
    (out / "summary.json").write_text(json.dumps(by_mode, indent=2) + "\n", encoding="utf-8")
    return by_mode


def main_cli(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--router-only",
        action="store_true",
        help="route the holdout questions and print intent counts",
    )
    parser.add_argument(
        "--cohort", choices=("simulated", "expert", "holdout-v2"), default="simulated"
    )
    parser.add_argument("--ids", help="comma-separated case IDs to run")
    parser.add_argument(
        "--mode",
        choices=("direct", "agentic", "cascade", "both", "cascade+agentic"),
        default="both",
    )
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--save-passages", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--skip-router", action="store_true", help="route all agentic cases as how_to"
    )
    parser.add_argument("--input-usd-per-m", type=float, default=0.40)
    parser.add_argument("--output-usd-per-m", type=float, default=1.60)
    args = parser.parse_args(argv)
    if args.save_passages:
        try:
            args.save_passages = passage_path(args.save_passages)
        except ValueError as error:
            parser.error(str(error))
    cases = load_cohort(args.cohort)
    if args.ids:
        selected = set(args.ids.split(","))
        cases = [case for case in cases if case.id in selected]
    if args.router_only:
        from collections import Counter

        from nimbus_api.agent.router import route_query
        from nimbus_api.llm import ChatLLM

        router_llm = ChatLLM.from_env()
        router_llm.model = os.getenv("ROUTER_MODEL") or router_llm.model
        counts = Counter()
        other = []
        for case in cases:
            decision = route_query(router_llm, case.question, product_name="Wix")
            counts[decision.intent] += 1
            if decision.intent not in {"how_to", "troubleshoot"}:
                other.append((case.id, decision.intent))
        print(f"total: {len(cases)}")
        print(f"intent_counts: {dict(sorted(counts.items()))}")
        print(f"other: {other}")
        return
    if args.limit is not None:
        cases = cases[: args.limit]
    modes = ["direct", "agentic"] if args.mode == "both" else args.mode.split("+")
    out = args.out or ROOT / "evals/reports" / f"m2-7-agent-vs-direct-{date.today().isoformat()}"
    from nimbus_api.llm import ChatLLM

    llm = ChatLLM.from_env()
    router_llm = ChatLLM.from_env()
    router_llm.model = os.getenv("ROUTER_MODEL") or llm.model
    execute = lambda case, mode, **kwargs: execute_case(
        case, mode, llm=llm, router_llm=router_llm, skip_router=args.skip_router, **kwargs
    )
    run(
        cases,
        modes,
        out,
        resume=args.resume,
        execute=execute,
        prompt_rate=args.input_usd_per_m,
        completion_rate=args.output_usd_per_m,
        cohort=args.cohort,
        save_passages=args.save_passages,
    )


if __name__ == "__main__":
    main_cli()
