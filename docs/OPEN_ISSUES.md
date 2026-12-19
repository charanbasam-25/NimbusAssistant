# Capstone review issues

The December 11, 2026 rubric review used commit `0dc048d`. Tick a fix
when it is published and link its evidence.

## Open

The React capstone review has no open checklist items.

- [ ] **V2 M1 follow-up.** Finish the [Wix answer quality comparison](TASKS.md#m1-follow-up--wix-baseline-improvements) before M2.1.

## Resolved

- [x] **V2 M1 recall follow-up.** Compared passage selection and depth on Wix. [Run evidence](../evals/reports/wix-selection-2026-12-19.md)

- [x] **V2 M1.9.** Published the [200-question Wix answer baseline and failure triage](../evals/reports/m1-baseline.md).

- [x] **V2 M1.8.** Published the [V2 retrieval metrics and per-question evidence](../evals/reports/m1-retrieval-v2-2026-12-19.md).

- [x] **V2 M1.7.** Verified serving [BM25 and weighted hybrid search](adr/006-corpus-and-tenancy.md#tenant-configuration) with tenant isolation.

- [x] **V2 M1.6.** Imported and embedded the pinned Wix corpus. [Counts and repeat run](../evals/reports/wixqa-m16-import-2026-12-19.json)

- [x] **V2 M1.5.** Validated [tenant configuration](adr/006-corpus-and-tenancy.md#tenant-configuration) and verified Nimbus Cloud compatibility.

- [x] **V2 M1.4.** Verified signed tenant scope and real database isolation. [Tenant rules](adr/006-corpus-and-tenancy.md#tenant-enforcement)

- [x] **V2 M1.3.** Added the [data card and provenance tiers](data-card-v2.md) and verified the schema on three fixtures per set.

- [x] **V2 M1.2.** Fetched and verified WixQA and TechQA-RAG-Eval.
  [Pinned corpus manifest](corpus-manifest-v2.json)

- [x] **V2 M1.1.** Verified the isolated [Mac setup](../NIMBUS_BUILD_HANDOFF.txt),
  migrations, tests, local models, and the published capstone tag.

- [x] **V2 M1.0.** Recorded orchestration, corpus and tenancy, and the Mac
  model budget in [ADRs 005–007](v2-plan.md#decision-records).

- [x] **Headline judge disclosure.** Added the unedited-answer result next
  to the calibration result and documented the false passes in the README.
- [x] **Judge test encoding.** Made UTF-8 explicit for all text reads and writes.
- [x] **Problem statement scope.** Defined the workspace user, the verified
  answer or confirmed ticket workflow, and the measurable goal.

- [x] **Demo.** The inline README GIF is the capstone demo.
  [Watch the walkthrough](../README.md#demo)
- [x] **Optional ticket follow-up.** Extended takeover wording, scoped the
  app-name blocklist to model pre-fill, and documented rejected confirmation
  separately from the browser draft-close check.
  [Routing and confirmation evidence](../evals/reports/ticket-drafting-routing-2026-12-11.md)

- [x] **Supplemental judge evaluation.** Scored eight separately labeled
  unedited answers with frozen v4. Agreement was 5/8, with three false passes.
  [Supplemental report](../evals/reports/capstone-judge-unedited-v4-2026-12-11.md)

- [x] **1. Judge confidence intervals.** Added 95% Wilson intervals to JSON,
  console output, and the v4 result summaries. The 0.85 gate is met on point
  estimates only. The existing v4 prompt, labels, and verdicts were preserved.
- [x] **2. Ticket routing scope.** Disclosed the 10 scenarios (7 decided by
  rules), repeated trials, post-fix scenario authorship, and original results.
- [x] **3. Documentation consistency.** Confirmed milestone 31 is complete,
  distinguished historical test counts by snapshot, and documented the owner
  review date and why the held-out notes are empty.

- [x] **Keep v5 prompt examples out of its holdout.** The published judge
   scores use frozen v4. If v5 is evaluated, treat questions used in its
   prompt examples as development and score a disjoint packet. [Published judge](../evals/datasets/capstone-judge/README.md)
