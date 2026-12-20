# Nimbus handoff

Nimbus v2 starts from the submitted capstone commit fa6d896 in a separate
checkout. The published v1-capstone tag points to that commit.
- [Plan](v2-plan.md)
- [Tasks](TASKS.md)
- [Decisions](adr/)
## Next step

M2.1 graph skeleton is next. Current chunk-level hybrid remains the Wix
serving ranker. The fresh review tied at 14/14 per ranker using shared
owner labels for A and B. WXR-08 and WXR-10 were excluded.
[Review results and labels](../evals/reports/wix-fresh-human-review.md)

The BM25 freshness gate passed. Migration 0013 adds scoped refresh with a
live fallback. Separate-connection writes, signed tenant isolation, and
top-five parity passed. Versioned postings measured 150.5 ms p95 at one
request and 168.0 ms at four concurrent requests. The serving lookup is
opt-in. [Verification and setup](../evals/reports/wix-bm25-refresh.md)

The 200-case expert replay, 48 paired answers, full-corpus encoder comparison, and single/concurrent score-fusion latency checks finished. [Results and per-case evidence](../evals/reports/wix-m1-verification/README.md)

## Done in v2

- M1.16 complete. Migration 0012 removes the eight tenant defaults and keeps
  tenant IDs required. Wix search defaults to hybrid. Upgrade and downgrade
  preserved row counts, and 98 focused tests passed.
  [Tenant rules](adr/006-corpus-and-tenancy.md#explicit-tenant-writes)

- M1.15 complete. BGE gained 9.75 simulated Recall@5 points against plain
  hybrid, but retrieval p95 was 14.31 s against the 500 ms gate. BGE stayed
  disabled. [Reranker evidence](../evals/reports/wix-reranker-2026-12-19.md)

- M1.14 complete. First-hit MMR raised simulated Recall@5 from 60.08% to
  61.50%, with multi-gold recall rising from 48.77% to 51.85%. Kept the serving
  selector unchanged. [Article ranking evidence](../evals/reports/wix-article-ranking-2026-12-19.md)

- M1.13 complete. Removing the title reduced simulated hybrid Recall@5 from
  66.67% to 65.42% on a shared temporary corpus. Kept the current Wix input
  and index. [Embedding input evidence](../evals/reports/wix-embedding-input-2026-12-19.md)

- M1.12 complete. Wix answers use equal-weight hybrid at depth 40 per ranker.
  Simulated Recall@5 rose from 59.33% to 60.08%, Recall@20 from 81.25% to
  86.67%, and retrieval p95 from 106.9 ms to 379.5 ms.
  [Sweep evidence](../evals/reports/wix-hybrid-sweep-2026-12-19.md)

- M1.11 complete. Wix uses 768 completion tokens and Nimbus Cloud uses 240.
  Both keep five primary pages plus siblings. 92 focused tests passed.
  [Tenant settings](adr/006-corpus-and-tenancy.md#tenant-configuration)

- M1.10 complete. On the simulated sample, 768 with the current selector
  released 22/24 and passed 13/24 on the local quality screen, versus 13/24
  released and 10/24 quality passes at 240. [Budget evidence](../evals/reports/wix-budget-2026-12-19.md)
- Wix passage selection raised expert context recall from 65.17% to 73.42%
  at comparable retrieval p95. Depth 40 found eight more gold candidate
  matches but did not improve selected context. [Selection and latency evidence](../evals/reports/wix-selection-2026-12-19.md)
- M1.9 complete. Dense answered 97 of 200 Wix expert questions. The release
  check withheld 103, including 99 incomplete completions at 240 tokens.
  Local v4 passed 87 of 95 usable judgments. [Baseline and case evidence](../evals/reports/m1-baseline.md)
- M1.8 complete. Dense led BM25 and hybrid on both 200-question Wix sets.
  The separate TechQA BM25 run scored 610 answerable questions and saved 300
  unanswerable rows. [Metrics and per-question evidence](../evals/reports/m1-retrieval-v2-2026-12-19.md)
- M1.7 complete. BM25 and weighted hybrid search apply tenant scope before
  ranking and return the shared retrieval shape. Live Wix checks returned
  five hits in each mode, zero Wix hits as guest, and confirmed BM25 used its
  GIN index. 302 unit and 11 integration tests passed.
- M1.6 complete. Imported 6,221 Wix articles and embedded 9,434 eligible passages.
  Four passages were excluded by the guardrail, leaving 6,220 articles with
  embeddings. The repeat import made zero model calls. Signed Wix keyword and
  dense search passed. [Run evidence](../evals/reports/wixqa-m16-import-2026-12-19.json)
- M1.5 complete. Nimbus Cloud and Wix load validated tenant configs. Nimbus
  Cloud keeps its existing defaults. Wix uses its own answer profile and will
  enable tickets when its catalog is ready. 292 unit and 9 integration tests passed.
- M1.4 complete. Migration 0010_tenant_hooks backfills existing rows to
  nimbus-cloud. Login signs the account tenant, and searches, tickets,
  feedback and trace review use that scope. Guest search uses the public
  Nimbus Cloud scope. Existing v2 sessions without a tenant claim must sign in
  again. The v2 suite passed 276 unit tests and 9 integration tests.
  [Tenant rules](adr/006-corpus-and-tenancy.md#tenant-enforcement)
- M1.3 complete and published in b30a942. The [data card](data-card-v2.md) records attribution, licenses,
  evaluation roles, and label tiers. The v2 provenance schema passed validation
  on three fixtures per set, and the focused run passed all 24 tests.
- M1.2 complete. Verified all four WixQA files: 6,221 articles, 200 expert
  questions, 200 simulated questions, and 6,221 synthetic questions (Wix.com
  AI Research, MIT). Verified 910 TechQA-RAG-Eval records (Apache-2.0) and its
  corpus archive. The TechQA card lists 908, but the pinned file contains 910.
  [Revisions, row counts, and checksums](corpus-manifest-v2.json)
- M1.1 complete. The isolated v2 database and Redis are healthy, migrations
  reached 0009_trace_review, and 249 unit tests and 7 integration tests passed.
  BGE-M3, Llama 3.2, and Qwen2.5 passed local smoke checks. The chat route
  returned HTTP 200. Readiness reported the empty embedding index.
  [Setup commands](../NIMBUS_BUILD_HANDOFF.txt)
- M1.0 complete. ADRs 005–007 are linked from the
  plan and each fits the kit's 60-line limit.
