# Nimbus handoff

Nimbus v2 starts from the submitted capstone commit `fa6d896` in a separate
checkout. The published `v1-capstone` tag points to that commit.

- [Plan](v2-plan.md)
- [Tasks](TASKS.md)
- [Decisions](adr/)

## Next step

M1.2 · Fetch and pin WixQA and TechQA-RAG-Eval. Record revisions, licenses,
row counts, and fetch dates in the v2 corpus manifest. [Task list](TASKS.md#m1--wixqa-corpus-tenant-hooks-hybrid-baseline)

## Done in v2

- M1.1 complete. The isolated v2 database and Redis are healthy, migrations
  reached `0009_trace_review`, and 249 unit tests and 7 integration tests passed.
  BGE-M3, Llama 3.2, and Qwen2.5 passed local smoke checks. The chat route
  returned HTTP 200. Readiness reported the empty embedding index.
  [Setup commands](../NIMBUS_BUILD_HANDOFF.txt)
- M1.0 complete. [ADRs 005–007](v2-plan.md#decision-records) are linked from the
  plan and each fits the kit's 60-line limit.
