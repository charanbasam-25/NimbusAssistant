"""Part 4 of the locked Wix plan. Resume only from completed per-case rows."""

import json
from collections import Counter

import psycopg
from m5_5a_rewrite import REPORTS, ROOT, run_set, split_cases
from m5_5a_rewrite_cache import CACHE, MODEL, NANO, RewriteCache
from nimbus_api.config import database_url, load_tenant_config
from run_retrieval_v2 import load_cases, wix_coverage
from verify_wix_holdout_v2 import load_locked

ARMS = {"l1": (MODEL, 48), "l2": (NANO, 96), "l3": (NANO, 48)}
FIXTURE = ROOT / "evals/fixtures/wix-holdout-v3.jsonl"
LOCK = "5d049e772740dcba869df4790cbe56155d7ed49709839c47ebdecbd1eceab43d"


def decision(results, winner):
    gains = {
        name: 100 * (values[winner][0] - values["baseline"][0]) for name, values in results.items()
    }
    peak = max(values[winner][-1] for values in results.values())
    win = (
        gains["verify"] >= 3 - 1e-10
        and gains["holdout-v3"] >= 3 - 1e-10
        and gains["expert"] >= -1 - 1e-10
        and peak <= 2000
    )
    return "WIN" if win else "NO WIN", gains, peak


def report(results, winner):
    verdict, gains, peak = decision(results, winner)
    line = (
        f"**{verdict}.** Dev selected {winner}. Recall@5 changed by "
        f"{gains['verify']:+.2f} points on verify, {gains['holdout-v3']:+.2f} on holdout v3 "
        f"and {gains['expert']:+.2f} on expert. Peak total p95 was {peak:,.1f} ms."
    )
    lines = [
        line,
        "",
        "# M5.5a HyDE latency results",
        "",
        (
            "The [plan](m5-5a-plan.md#part-4-hyde-latency-m55c) requires +3 points on both verify and holdout v3, "
            "an expert drop of at most 1 point and total p95 at or below 2,000 ms. "
            "Dev is on its second HyDE use, verify on its third and holdout v3 on its first. "
            "The 28 answerable holdout cases are decisive. All tenants keep query rewriting off."
        ),
        "",
    ]
    labels = {
        "baseline": "Serving",
        "l1": "l1 · mini 48",
        "l2": "l2 · nano 96",
        "l3": "l3 · nano 48",
    }
    counts = Counter()
    for name, values in results.items():
        path = REPORTS / f"m5-5a-hyde-{name}.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        lines.extend(
            [
                f"## {name.title()} · {len(rows) // len(values)} questions",
                "",
                f"[Per-case rows]({path.name})",
                "",
                "| Configuration | Article Recall@5 | MRR@20 | Rewrite p95 (ms) | Retrieval p95 (ms) | Total p95 (ms) |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for arm, (recall, mrr, rewrite, retrieval, total) in values.items():
            lines.append(
                f"| {labels[arm]} | {recall:.2%} | {mrr:.4f} | {rewrite:.1f} | {retrieval:.1f} | {total:.1f} |"
            )
        lines.append("")
        for row in rows:
            arm = row["arm"]
            counts[arm, "calls"] += 1
            counts[arm, "truncated"] += row["finish_reason"] == "length"
            counts[arm, "fallback"] += row["fallback"]
    lines.extend(
        [
            "## Hosted calls",
            "",
            "| Arm | Calls | Truncated | Fallbacks |",
            "|---|---:|---:|---:|",
        ]
    )
    for arm in ARMS:
        lines.append(
            f"| {arm} | {counts[arm, 'calls']} | {counts[arm, 'truncated']} | {counts[arm, 'fallback']} |"
        )
    cost = 0
    tokens = Counter()
    for row in map(json.loads, CACHE.read_text().splitlines()):
        if "finish_reason" not in row:
            continue
        usage = row["usage"]
        tokens.update(usage)
        rate = 0.40 if row["model"] == MODEL else 0.10
        cached = usage.get("cached_prompt_tokens", 0)
        cost += (
            rate * (usage["prompt_tokens"] - 0.75 * cached + 4 * usage["completion_tokens"]) / 1e6
        )
    lines.extend(
        [
            "",
            (
                f"Estimated API cost was **${cost:.6f}** for {tokens['prompt_tokens']:,} input and "
                f"{tokens['completion_tokens']:,} output tokens. The [cache](m5-5a-rewrite-cache/outputs.jsonl) includes Part 3. "
                "Cost includes only new rows with finish reasons. Rates per million input and output tokens were "
                "$0.40 and $1.60 for mini, $0.10 and $0.40 for nano, with a 75% cached input discount."
            ),
            "",
            (
                f"l1 used `{MODEL}` and l2 and l3 used `{NANO}`. All calls used temperature zero and the "
                "same [HyDE prompt](../../prompts/hyde.v1.md). Truncation means the provider returned "
                "`finish_reason=length`. The retrieval path uses usable partial passages and falls back to "
                "the original query for empty or invalid output. Fallback counts include identical output."
            ),
            "",
            (
                "Each arm used a live rewrite of the masked question for dense retrieval and the original for BM25. "
                "The serving path used guest access, 40 candidates per retriever, article scoring and 5+siblings. "
                "Total p95 uses per-case sums, so the stage percentiles need not add up. "
                "The timings cover retrieval through passage selection and exclude answer generation."
            ),
            "",
        ]
    )
    (REPORTS / "m5-5a-hyde-latency.md").write_text("\n".join(lines))
    print(line, flush=True)


def main():
    entry, sets = split_cases()
    settings = load_tenant_config("wix").retrieval
    if (
        settings.query_rewrite,
        settings.rerank,
        settings.answer_mode,
        settings.top_k,
        settings.answer_selection,
        settings.answer_max_tokens,
    ) != ("none", "none", "hybrid-article-score", 5, "5+siblings", 768):
        raise ValueError("Serving baseline changed")
    arms = {"baseline": settings}
    caches = {}
    for arm, (model, cap) in ARMS.items():
        arms[arm] = settings.model_copy(
            update={
                "query_rewrite": "hyde",
                "hyde_model": model,
                "hyde_max_tokens": cap,
            }
        )
        caches[arm] = RewriteCache(model=model, max_tokens=cap)
    results = {}
    with psycopg.connect(database_url()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        allowed, _ = wix_coverage(db, entry["revision"], 6221)

        def run(name, cases, configs):
            results[name] = run_set(
                db, name, cases, configs, allowed, caches, prefix="hyde", live=True
            )

        run("dev", sets["dev"], arms)
        dev = results["dev"]
        winner = max(ARMS, key=lambda a: (dev[a][0], dev[a][1], -dev[a][-1]))
        print("Dev winner", winner, flush=True)
        picked = {"baseline": settings, winner: arms[winner]}
        run("verify", sets["verify"], picked)
        run("expert", load_cases(ROOT, "expert")[-1], picked)
        cases, checksum = load_locked(entry, FIXTURE)
        if checksum != LOCK:
            raise ValueError("Holdout v3 differs from 651a76f")
        run("holdout-v3", cases, picked)
    report(results, winner)


if __name__ == "__main__":
    main()
