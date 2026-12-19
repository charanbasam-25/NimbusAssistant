# Nimbus handoff

Nimbus v2 starts from the submitted capstone commit `fa6d896` in a separate
checkout. The published `v1-capstone` tag points to that commit.

- [Plan](v2-plan.md)
- [Tasks](TASKS.md)
- [Decisions](adr/)

## Next step

**M1 follow-up · Test a larger completion budget with fixed evidence.**
Depth 20 stays the retrieval baseline. Seven distinct articles is the selection
challenger for a separate answer-quality comparison before M2.1.
[Task list](TASKS.md#m1-follow-up--wix-baseline-improvements)

## Done in v2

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
- M1.4 complete. Migration `0010_tenant_hooks` backfills existing rows to
  `nimbus-cloud`. Login signs the account tenant, and searches, tickets,
  feedback and trace review use that scope. Guest search uses the public
  Nimbus Cloud scope. Existing v2 sessions without a tenant claim must sign in
  again. The v2 suite passed 276 unit tests and 9 integration tests.
  [Tenant rules](adr/006-corpus-and-tenancy.md#tenant-enforcement)
- M1.3 complete and published in `b30a942`. The [data card](data-card-v2.md) records attribution, licenses,
  evaluation roles, and label tiers. The v2 provenance schema passed validation
  on three fixtures per set, and the focused run passed all 24 tests.
- M1.2 complete. Verified all four WixQA files: 6,221 articles, 200 expert
  questions, 200 simulated questions, and 6,221 synthetic questions (Wix.com
  AI Research, MIT). Verified 910 TechQA-RAG-Eval records (Apache-2.0) and its
  corpus archive. The TechQA card lists 908, but the pinned file contains 910.
  [Revisions, row counts, and checksums](corpus-manifest-v2.json)
- M1.1 complete. The isolated v2 database and Redis are healthy, migrations
  reached `0009_trace_review`, and 249 unit tests and 7 integration tests passed.
  BGE-M3, Llama 3.2, and Qwen2.5 passed local smoke checks. The chat route
  returned HTTP 200. Readiness reported the empty embedding index.
  [Setup commands](../NIMBUS_BUILD_HANDOFF.txt)
- M1.0 complete. [ADRs 005–007](v2-plan.md#decision-records) are linked from the
  plan and each fits the kit's 60-line limit.
