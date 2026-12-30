# M5.5a query rewrite results

**NO WIN.** Dev selected q3 · HyDE. Recall@5 changed by +8.17 points on dev, +4.50 on verify and +9.42 on expert. The highest total p95 for q3 was 3,596.0 ms.

The [plan](m5-5a-plan.md#part-3-query-rewrite) requires at least +3 points on both simulated splits, an expert drop of at most 1 point and total p95 at or below 2,000 ms. Manual review of dev informed the hypothesis, so dev is optimistic. Verify is decisive. Holdout v2 is a final check. All tenants default to no rewrite.

## Dev · 100 questions

[Per-case rows](m5-5a-rewrite-dev.jsonl)

| Configuration | Article Recall@5 | MRR@20 | Rewrite p95 (ms) | Retrieval p95 (ms) | Total p95 (ms) |
|---|---:|---:|---:|---:|---:|
| Serving | 58.83% | 0.4670 | 0.0 | 138.3 | 138.3 |
| q1 · rewrite | 65.67% | 0.5073 | 1671.6 | 136.5 | 1801.3 |
| q2 · fuse | 67.00% | 0.5239 | 1671.6 | 273.7 | 1947.9 |
| q3 · HyDE | 67.00% | 0.5473 | 2763.2 | 152.6 | 2907.1 |

## Verify · 100 questions

[Per-case rows](m5-5a-rewrite-verify.jsonl)

| Configuration | Article Recall@5 | MRR@20 | Rewrite p95 (ms) | Retrieval p95 (ms) | Total p95 (ms) |
|---|---:|---:|---:|---:|---:|
| Serving | 69.00% | 0.5421 | 0.0 | 137.3 | 137.3 |
| q3 · HyDE | 73.50% | 0.5798 | 2731.6 | 203.8 | 2893.8 |

## Expert · 200 questions

[Per-case rows](m5-5a-rewrite-expert.jsonl)

| Configuration | Article Recall@5 | MRR@20 | Rewrite p95 (ms) | Retrieval p95 (ms) | Total p95 (ms) |
|---|---:|---:|---:|---:|---:|
| Serving | 66.67% | 0.5356 | 0.0 | 144.3 | 144.3 |
| q3 · HyDE | 76.08% | 0.5849 | 3406.8 | 203.1 | 3596.0 |

## Holdout-V2 · 40 questions

[Per-case rows](m5-5a-rewrite-holdout-v2.jsonl)

| Configuration | Article Recall@5 | MRR@20 | Rewrite p95 (ms) | Retrieval p95 (ms) | Total p95 (ms) |
|---|---:|---:|---:|---:|---:|
| Serving | 87.50% | 0.6750 | 0.0 | 142.3 | 142.3 |
| q3 · HyDE | 93.75% | 0.6987 | 2550.7 | 198.4 | 2740.4 |

## Reviewed dev misses

A fix means at least one gold article reached the top five. The 11 reviewed IDs have the prefix `simulated:` and numbers 1, 74, 94, 105, 109, 115, 130, 140, 141, 169 and 193. All 11 missed on serving.

| Arm | Fixed | IDs fixed |
|---|---:|---|
| q1 | 2/11 | 74, 130 |
| q2 | 2/11 | 74, 130 |
| q3 | 5/11 | 1, 94, 115, 130, 141 |

## Hosted cost and method

The [output cache](m5-5a-rewrite-cache/outputs.jsonl) contains 540 calls to `gpt-4.1-mini-2025-04-14` at temperature zero. The estimated total hosted cost was **$0.071418** including a synthetic connectivity check ($0.000008). The experiment used 49,443 input tokens (0 cached by the provider) and 32,271 output tokens, costing $0.071411 at the [published rates](https://developers.openai.com/api/docs/models/gpt-4.1-mini).

The [rewrite](../../prompts/query-rewrite.v1.md) and [HyDE](../../prompts/hyde.v1.md) prompts use generic instructions. The runner masks questions before sending and masks outputs before saving. Cache keys include the prompt version and hash, pinned model and masked question. Replays use the original hosted timings. q1 and q2 share a single rewrite.

All arms used guest-scoped Wix retrieval, local BGE-M3 and BM25 postings with 40 candidates per retriever. q2 averages the two normalized article scores, each using 60% dense and 40% lexical weight. q3 changes only the dense input. Retrieval includes fusion and 5+siblings selection. q2 counts both search times. Total p95 uses the per-case sums of rewrite and retrieval, so the stage percentiles need not add up.

The dev run cached model outputs before retrieval. The timings estimate serial request latency from the measured stages. They exclude answer generation and do not establish answer quality.
