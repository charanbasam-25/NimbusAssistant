# M5.5a reranker results

**NO WIN.** Dev selected r2 · BGE 10. Recall@5 changed by +2.67 points on dev, +0.50 on verify and +0.75 on expert. The highest total p95 for r2 was 1,160.5 ms.

The [plan](m5-5a-plan.md#part-2-reranker) requires at least +3 points on both simulated splits, an expert drop of at most 1 point and total p95 at or below 1,500 ms. Holdout v2 is a final check. All tenants still default to no rerank.

## Dev · 100 questions

[Per-case rows](m5-5a-rerank-dev.jsonl)

| Configuration | Article Recall@5 | MRR@20 | Retrieval p95 (ms) | Rerank p95 (ms) | Total p95 (ms) |
|---|---:|---:|---:|---:|---:|
| Serving | 58.83% | 0.4670 | 206.8 | 0.0 | 206.8 |
| r1 · BGE 15 | 59.50% | 0.4264 | 206.8 | 1203.1 | 1396.9 |
| r2 · BGE 10 | 61.50% | 0.4286 | 206.8 | 825.3 | 1024.9 |
| r3 · MiniLM 15 | 54.17% | 0.4599 | 206.8 | 80.9 | 294.1 |

## Verify · 100 questions

[Per-case rows](m5-5a-rerank-verify.jsonl)

| Configuration | Article Recall@5 | MRR@20 | Retrieval p95 (ms) | Rerank p95 (ms) | Total p95 (ms) |
|---|---:|---:|---:|---:|---:|
| Serving | 69.00% | 0.5421 | 197.7 | 0.0 | 197.7 |
| r2 · BGE 10 | 69.50% | 0.5230 | 197.7 | 854.7 | 1035.4 |

## Expert · 200 questions

[Per-case rows](m5-5a-rerank-expert.jsonl)

| Configuration | Article Recall@5 | MRR@20 | Retrieval p95 (ms) | Rerank p95 (ms) | Total p95 (ms) |
|---|---:|---:|---:|---:|---:|
| Serving | 66.67% | 0.5356 | 199.5 | 0.0 | 199.5 |
| r2 · BGE 10 | 67.42% | 0.5501 | 199.5 | 980.4 | 1160.5 |

## Holdout-V2 · 40 questions

[Per-case rows](m5-5a-rerank-holdout-v2.jsonl)

| Configuration | Article Recall@5 | MRR@20 | Retrieval p95 (ms) | Rerank p95 (ms) | Total p95 (ms) |
|---|---:|---:|---:|---:|---:|
| Serving | 87.50% | 0.6750 | 183.5 | 0.0 | 183.5 |
| r2 · BGE 10 | 92.50% | 0.8542 | 183.5 | 900.3 | 1078.8 |

## Method and limits

Each question shared one guest-scoped hybrid retrieval with 40 candidates per retriever, local BGE-M3 embeddings and BM25 postings. The serving baseline uses article scoring and 5+siblings. Each arm reordered the first 10 or 15 distinct articles using the first fused passage for each. The heading and body together used at most 256 model tokens. The remaining articles kept their order. The runner checked that every arm retained the same article pool.

The Mac GPU ran the pinned BGE model in float16 and MiniLM in float32 with SDPA and batches of eight. Both models were loaded and warmed before timing. Retrieval includes embedding, SQL, fusion and passage selection. Reranking includes tokenization, GPU inference, reading scores back and reordering. Total p95 uses per-question sums, so it can differ from the sum of the two stage percentiles.

The December 19 BGE benchmark covered all 200 simulated cases without tuning on them. It used full passages and a different baseline. This run used the locked split and selected by dev Recall@5, then MRR@20, then total p95. The article metrics measure retrieval only. No answer generation ran.
