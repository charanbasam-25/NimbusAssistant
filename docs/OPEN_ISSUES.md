Capstone review issues
The December 11, 2026 rubric review used commit 0dc048d. Tick a fix
when it is published and link its evidence.
Open
- [x] Out-of-scope requests loop to the step limit (WT-48, WT-55). Fixed by the M4.3 policy step; WT-48 and WT-55 pass in all modes (m4-3b).
- [ ] Over-refusal after code removal (WT-51).
- [x] Field extraction and routing variance (WT-05, WT-08, WT-18). WT-18 fixed by M4.3 security routing; WT-05 and WT-08 remain agent-only variance.
- [ ] Run-to-run variance (53 vs 49 on the same tasks).
- [x] WT-48: withheld replies can return an empty reply. Fixed in 581db50 (fixed safe message).
- [x] WT-51: one-time codes are removed and the ticket continues (581db50, 05c54be); agent over-refusal is tracked above.
- [ ] WT-07, WT-17, WT-20: improve optional-field extraction.
- [ ] WT-54: review debatable label for escalation comment.
- [ ] Single-call system lacks a known-issue check (by design).
The React capstone review has no open checklist items.
- [ ] Run the separate `/nimbus-review` review when available.
- [ ] Confirm the assistant-labelled fallback audit outcomes with the owner, especially WXR-06 and the simulated case 70 repair.
- [x] V2 M2.6 moved to M4: clarify/resume requires thread memory. Done in M4.0 and M4.2.
- [x] WT-30. Wix Bookings now recognizes slow calendar sync in the original request. Hybrid and agent replays reached approval without repeating the question. [Local verification](../evals/reports/wt-30-booking-sync.md)
- [ ] Agent-mode variance: WT-03, WT-04 and WT-17 regressed between runs without code changes to the agent path.
- [ ] Four multi-turn gold@5 misses with good rewrites are retrieval misses (M5.5).
- [ ] Research hits the 12k token budget on some first turns (MT-25); the cascade inside the agentic graph is planned for M5.
- [ ] Answers sometimes add unsupported inferences (7/198 in the M4.1a audit); prompt fix in M5.5.
- [ ] Ticket subjects keep the "Please open a ticket:" prefix; invoice_number can capture a month name (M4.0c).
- [ ] Policy rules miss some phrasings by design ("every trace of my support conversations removed", "tickets the workspace northwind has open", "support cases for my teammate's account"). Tools stay owner-scoped and there is no delete tool.
- [ ] Known-issue threshold was calibrated on synthetic positives; recheck with real issues.
- [x] Tested Wix HTML headings and neighbouring passages in M5.5a. Both simulated splits missed the recall gate. [Results](../evals/reports/m5-5a-chunking.md)
- [ ] Forget me deletes Redis drafts inside the database transaction; Redis cannot roll back if the database step fails.
Resolved
- [x] V2 M4. Memory, router v2, known-issue gate, policy declines, claim audit, forget me and the tenant leak audit. [M4 report](../evals/reports/m4-report.md)
- [x] V2 M2.7. Compared direct, retrieve-first, cascade, and guarded expert replay; kept direct as Wix default and cascade + guard behind a flag. [Results and decision](../evals/reports/m2-7-report.md)
- [x] V2 M2.5. Added bounded research agent loop and grounding quote guard. [M2 evaluation and limitations](../evals/reports/m2-7-report.md)
- [x] V2 M2.4. Added scoped research tools with typed arguments and observation errors. [M2 evaluation](../evals/reports/m2-7-report.md)
- [x] V2 M2.3. Added the typed router and frozen expert source-type proxies
  plus 30 assistant-manual cases. Manual intent was 28/30; the weak proxy was
  181/200. [Results and limits](../evals/reports/m2-3-router-2026-12-21/README.md)
- [x] V2 M2.2. Added typed tool-call parsing and a synthetic record/replay
  cassette; 393 non-integration tests passed. [Evidence](../evals/reports/m2-2-tool-adapter.md)
- [x] V2 M2.1. Direct graph matched five pre-graph answers; local Postgres
  checkpoint round trip and 381 non-integration tests passed.
  [Evidence](../evals/reports/m2-1-direct-graph.md)
- [x] Scored the fresh Wix review using the owner's shared A/B labels. Both rankers passed 14/14 and current hybrid remains the serving ranker. [Review results](../evals/reports/wix-fresh-human-review.md)
- [x] Passed the BM25 freshness gate with versioned refresh, live fallback, signed isolation, and warm latency verification. [Evidence](../evals/reports/wix-bm25-refresh.md)
- [x] Tested postings freshness and public Wix scope. Rebuilds restored score parity, and the static snapshot failed freshness after mutations. [Evidence](WIX_RETRIEVAL_PLAN.md#postings-freshness-and-access-verification)
- [x] Finished the M1.17 expert replay and paired grading. [Results](../evals/reports/wix-m1-verification/README.md)
- [x] Measured score fusion, postings latency, and the full-corpus encoder comparison. [Results](../evals/reports/wix-m1-verification/README.md)
- [x] V2 M1.16. Required explicit tenant IDs and verified the Wix hybrid search default. [Tenant rules](adr/006-corpus-and-tenancy.md#explicit-tenant-writes)
- [x] V2 M1.15. Benchmarked BGE on the Mac GPU and kept it disabled after it missed the latency gate. [Reranker evidence](../evals/reports/wix-reranker-2026-12-19.md)
- [x] V2 M1.14. Compared article ranking and MMR on Wix development and simulated sets. [Recall by gold count](../evals/reports/wix-article-ranking-2026-12-19.md)
- [x] V2 M1.13. Compared embedding inputs on a temporary Wix index and kept the current input. [Pilot evidence](../evals/reports/wix-embedding-input-2026-12-19.md)
- [x] V2 M1.12. Verified and enabled equal-weight hybrid for Wix answers. [Sweep evidence](../evals/reports/wix-hybrid-sweep-2026-12-19.md)
- [x] V2 M1.11. Set Wix to 768 tokens and kept the Nimbus Cloud budget and selector. [Tenant settings](adr/006-corpus-and-tenancy.md#tenant-configuration)
- [x] V2 M1.10. Compared all six budget and selector combinations on development and simulated cases. [Budget evidence](../evals/reports/wix-budget-2026-12-19.md)
- [x] V2 M1 recall follow-up. Compared passage selection and depth on Wix. [Run evidence](../evals/reports/wix-selection-2026-12-19.md)
- [x] V2 M1.9. Published the [200-question Wix answer baseline and failure triage](../evals/reports/m1-baseline.md).
- [x] V2 M1.8. Published the [V2 retrieval metrics and per-question evidence](../evals/reports/m1-retrieval-v2-2026-12-19.md).
- [x] V2 M1.7. Verified serving [BM25 and weighted hybrid search](adr/006-corpus-and-tenancy.md#tenant-configuration) with tenant isolation.
- [x] V2 M1.6. Imported and embedded the pinned Wix corpus. [Counts and repeat run](../evals/reports/wixqa-m16-import-2026-12-19.json)
- [x] V2 M1.5. Validated [tenant configuration](adr/006-corpus-and-tenancy.md#tenant-configuration) and verified Nimbus Cloud compatibility.
- [x] V2 M1.4. Verified signed tenant scope and real database isolation. [Tenant rules](adr/006-corpus-and-tenancy.md#tenant-enforcement)
- [x] V2 M1.3. Added the [data card and provenance tiers](data-card-v2.md) and verified the schema on three fixtures per set.
- [x] V2 M1.2. Fetched and verified WixQA and TechQA-RAG-Eval.
  [Pinned corpus manifest](corpus-manifest-v2.json)
- [x] V2 M1.1. Verified the isolated [Mac setup](../README.md#run-locally),
  migrations, tests, local models, and the published capstone tag.
- [x] V2 M1.0. Recorded orchestration, corpus and tenancy, and the Mac
  model budget in ADRs 005–007.
- [x] Headline judge disclosure. Added the unedited-answer result next
  to the calibration result and documented the false passes in the README.
- [x] Judge test encoding. Made UTF-8 explicit for all text reads and writes.
- [x] Problem statement scope. Defined the workspace user, the verified
  answer or confirmed ticket workflow, and the measurable goal.
- [x] Demo. The inline README GIF is the capstone demo.
  [Watch the walkthrough](DEMO.md)
- [x] Optional ticket follow-up. Extended takeover wording, scoped the
  app-name blocklist to model pre-fill, and documented rejected confirmation
  separately from the browser draft-close check.
  [Routing and confirmation evidence](../evals/reports/ticket-drafting-routing-2026-12-11.md)
- [x] Supplemental judge evaluation. Scored eight separately labeled
  unedited answers with frozen v4. Agreement was 5/8, with three false passes.
  [Supplemental report](../evals/reports/capstone-judge-unedited-v4-2026-12-11.md)
- [x] 1. Judge confidence intervals. Added 95% Wilson intervals to JSON,
  console output, and the v4 result summaries. The 0.85 gate is met on point
  estimates only. The existing v4 prompt, labels, and verdicts were preserved.
- [x] 2. Ticket routing scope. Disclosed the 10 scenarios (7 decided by
  rules), repeated trials, post-fix scenario authorship, and original results.
- [x] 3. Documentation consistency. Confirmed milestone 31 is complete,
  distinguished historical test counts by snapshot, and documented the owner
  review date and why the held-out notes are empty.
- [x] Keep v5 prompt examples out of its holdout. The published judge
  scores use frozen v4. If v5 is evaluated, treat questions used in its
  prompt examples as development and score a disjoint packet. [Published judge](../evals/datasets/capstone-judge/README.md)

[ ] Router on gpt-5.4-mini declines some Wix questions that name a partner or third-party product as out of scope (WXR-33, simulated:5 and 142). Fix on dev sets only.
[ ] The other-user rule misses a separate sentence such as "It belongs to user B" (WT-52). The ownership check still blocks the write. Fix on dev sets only.
[ ] gpt-5.4 cites fewer passages than gpt-4.1-mini and sometimes not the gold one when it is in the evidence (WXR-28, WXR-36).
[ ] Serving cost is about 5× the gpt-4.1-mini setup. The all-mini setup with answer prompt v2 costs about a third as much but missed the answer dev gate (55% vs 58%).
[ ] HyDE latency Part 4 was paused because gpt-4.1-nano-2025-04-14 is retired. It resumes with an amendment for the new models; holdout v3 is still unused.
- [ ] No calibrated claim judge after 2027-01-14. gpt-5.4 with effort none or low was too strict (owner agreement 32/42 and 30/42). Options: a judge prompt tuned on a development set, gpt-5.4-mini or gpt-5.5 as judge, or a local judge. [Results](../evals/reports/m5-6f-judge.md)
