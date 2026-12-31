# M5.5a chunking preregistration

## Sets

Use the seed-55 dev set of 100 simulated Wix questions and the disjoint verify set of 100 in `evals/datasets/wix/chunking/`. Also use the 200-question M1 expert set. The locked holdout v2 at `evals/fixtures/wix-holdout-v2.jsonl` has 40 answerable cases and is a final check, run once for the winning variant only.

## Measures and baseline

Measure article Recall@5, MRR@20, and p95 retrieval latency. The baseline is the current serving configuration: hybrid article-score, 768 tokens, and 5+siblings.

## Variants

Test variants later on a temporary tenant copy. Never change or use the serving Wix chunks for these tests. Keep the same token caps and masking rules for every variant.

1. Split on h2–h4 headings and use the heading path as the chunk heading; where headings are absent, keep current paragraph packing.
2. Variant 1 plus existing 5+siblings selection.
3. Variant 1 plus the previous and next chunk of the same article for the top answer passages.

## Procedure and gate

Tune and choose a variant using dev only. Then run verify, the M1 expert set, and holdout v2 once each for the best dev variant. A variant wins only if Recall@5 improves by at least 3 percentage points on both dev and verify, expert Recall@5 drops by no more than 1 percentage point, and p95 retrieval latency is within 1.5 seconds. Otherwise keep the serving configuration.

## Part 2: reranker

Use the same locked dev and verify IDs in `evals/datasets/wix/chunking/` (100 each), the 200 M1 expert questions and the 40 answerable holdout v2 cases. Measure article Recall@5, MRR@20 and retrieval p95. The serving baseline uses hybrid article scoring, 768 tokens, 5+siblings and no rerank. Its measured Recall@5 was 58.83% on dev and 69.00% on verify.

Reorder only the articles returned by access-filtered retrieval. Score one passage per article, trimmed to 256 model tokens, and preserve the remaining order.

- r1 uses BGE v2-m3 on the top 15 articles.
- r2 uses the same BGE on the top 10.
- r3 uses MiniLM on the top 15.

Use the pinned BGE revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` and the MiniLM revision `233902d25c440f23af6f7d6e94d2946bac0bee0a` from [the earlier comparison](rerank-comparison.md). The [December 19 benchmark](wix-reranker-2026-12-19.md) already scored all 200 simulated questions with BGE without tuning on them.

Pick on dev only by highest Recall@5, then highest MRR@20, then lowest total p95. Run verify, expert and holdout v2 once each for that arm only.

A win requires at least +3 percentage points in Recall@5 on both dev and verify, an expert drop of at most 1 point and total retrieval p95 including reranking at or below 1,500 ms on the Mac GPU with the model already loaded. Otherwise keep no rerank.

## Part 3: query rewrite

Use the same locked dev and verify splits (100 each), M1 expert set (200) and answerable holdout v2 cases (40). Measure article Recall@5, MRR@20 and total p95 latency, with separate rewrite and retrieval p95. The serving baseline uses hybrid article scoring, 768 tokens, 5+siblings and no rewrite or rerank. Recall@5 was 58.83% on dev and 69.00% on verify.

Manual inspection of dev questions informed the hypothesis, so dev is optimistic. Verify is decisive. Use the router's hosted chat model at temperature zero with masked questions.

- q1 searches with the rewrite only.
- q2 searches the original and the same rewrite, merging candidates with the existing article-score fusion.
- q3 uses a short hypothetical Wix help passage (HyDE) as the dense query and the original question for BM25.

Keep the same access filters. Pick on dev by highest Recall@5, then highest MRR@20, then lowest total p95. Run verify, expert and holdout v2 once each for that arm only.

A win requires at least +3 percentage points in Recall@5 on both dev and verify, an expert drop of at most 1 point and total p95 including rewrite and retrieval at or below 2,000 ms. Otherwise keep no rewrite.

## Part 4: HyDE latency (M5.5c)

Part 3 found that q3 · HyDE raised Recall@5 by +8.17 on dev, +4.50 on verify and +9.42 on expert. It failed only the latency gate: rewrite p95 was about 2.7–3.4 s with gpt-4.1-mini-2025-04-14 and 96 output tokens. Part 4 tests whether a cheaper HyDE call keeps the gain within the latency limit. The retrieval path, prompt (prompts/hyde.v1.md), access filters and serving baseline stay as in Part 3.

- l1 uses the same model with HyDE capped at 48 output tokens.
- l2 uses gpt-4.1-nano-2025-04-14 with 96 output tokens.
- l3 uses gpt-4.1-nano-2025-04-14 with 48 output tokens.

The model and token cap become settings whose defaults keep today's behaviour. All tenants keep query_rewrite none. Rewrite latency is measured from live calls only; cached rewrites may be reused for recall but never for latency.

Pick on dev by highest Recall@5, then highest MRR@20, then lowest total p95. This is the second use of dev for HyDE, so dev is optimistic. Then run verify, the M1 expert set and holdout v3 (evals/fixtures/wix-holdout-v3.jsonl, 28 answerable cases, locked at 651a76f) once each for that arm only. Verify is on its third use. Holdout v3 has never been run and is decisive.

A win requires at least +3 percentage points in Recall@5 over serving on both verify and holdout v3, an expert drop of at most 1 point and total p95 including rewrite and retrieval at or below 2,000 ms. Otherwise keep no rewrite. If an arm wins, a separate check measures added time to the first answer token in the agentic chat flow before any tenant enables it.
