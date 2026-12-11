# Nimbus progress checklist

Updated 2026-12-11. **The capstone submission includes a working chat and ticket demo, a final report, and the verified evaluation results.** Judge calibration is documented, and the published assisted ticket flow has a fresh routing benchmark. [Final report](FINAL_REPORT.md) · [Recorded demo](DEMO.md)

## Completed steps

- [x] **Publish reproducible judge evidence and verify Recall@5.** Exported masked inputs and 90 owner labels for the runnable judge. Reproduced 94.44% Recall@5 on the submitted 1,137-passage index with identical page rankings on all 18 questions. [Judge packet](../evals/datasets/capstone-judge/README.md) · [Index verification](../evals/reports/serving-pipeline.md#recall5-index-verification)

- [x] **39. Fix takeover and mixed billing/deploy routing.** Explicit takeover reports route to Security concern. Mixed issues go to manual selection unless the user states a priority. Manual and assisted both passed 30/30 fresh trials, with no premature or unexpected tickets. Passed 53 focused tests and the signed ticket integration. The remaining limit is coverage beyond the ten synthetic descriptions. [Results and commands](../evals/reports/ticket-drafting-routing-2026-12-11.md)

- [x] **1. Load the documentation.** Imported 51 guides from a pinned version of Learn React and split them by heading into 1,099 passages. The database also holds 38 fictional Nimbus Cloud pages for testing access permissions. [Data card](data-card.md) · [Pinned source](corpus-manifest.json)
- [x] **2. Prepare questions for evaluation.** Paraphrased Stack Overflow questions and checked them against the pinned guides. The set contains 18 answerable questions and seven outside the scope of the docs. All 25 labels are assistant-reviewed. [Questions 1–5](../evals/labeling/react-pilot.md) · [Questions 6–25](../evals/labeling/react-batch-02.md)
- [x] **3. Build and compare search methods.** Tested keyword search, BM25, BGE-M3 vectors and a combination of keyword and vector results. BGE-M3 uses one embedding per existing passage. After a source-label correction, BGE-M3 had the highest page Recall@5 (94.44%). Rewriting the questions reduced it to 72.22%. Use the original question for vector search. [Corrected scores and diagnosis](../evals/reports/react-answers-25.md#row-count-passage-diagnosis)
- [x] **4. Check access permissions.** The vector search access evaluation found zero unauthorized results across 51 synthetic cases. [Access report](../evals/reports/vector-bge-m3-access.json)
- [x] **5. Measure answer quality.** With five retrieved passages and prompt v0.1, local Llama 3.2 gave complete, correct, cited answers to 2 of 18 answerable questions. It appropriately declined all seven outside the docs. [Baseline and question-by-question grades](../evals/reports/react-answers-25.md)
- [x] **6. Inspect what reached the model.** For the 18 answerable questions, 11 prompts contained direct evidence, four had examples the model could adapt, and three lacked a needed fact. For example, one passage showed both filtering the array and passing it to the setter. Llama described only the filtering step. [Passage review](../evals/reports/react-answers-25.md#evidence-audit-of-the-eight-substantive-answers)
- [x] **7. Test a prompt change.** Asked Llama to identify a supporting line before answering. On the 11 direct-evidence questions, complete and cited answers fell from 2 to 1. Appropriate refusals fell from 7 to 6 on the seven controls. Kept prompt v0.1. [Experiment and grading notes](../evals/reports/react-answers-25.md#replay-with-a-supporting-line-instruction)

- [x] **8. Compare GPT-4.1 with Llama 3.2.** The retry completed all 18 requests. Complete, supported answers rose from 2/11 to 10/11 on direct evidence. Correct abstentions fell from 7/7 to 6/7. [Hosted model results](../evals/reports/react-answers-25.md#successful-gpt-41-replay)

- [x] **9. Test the seven remaining questions.** GPT-4.1 passed three of four cases with adaptable examples and zero of three missing a needed fact. [Per-question findings](../evals/reports/react-answers-25.md#gpt-41-on-the-remaining-seven-questions)

- [x] **10. Test the missing passages.** Replacing passage five by hand raised strict passes from 0/3 to 2/3. Focus and row count passed. The fetch-helper explanation improved, but the example still missed the fix. [Three-case replay](../evals/reports/react-answers-25.md#replacing-the-fifth-passage-for-the-three-retrieval-misses)

- [x] **11. Locate the missing chunks.** Focus ranked 14, fetch-helper dependencies 19 and the row-count loop 392. The row-count page first appeared at rank 17. [Rank measurements](../evals/reports/react-answers-25.md#exact-ranks-of-the-three-missing-passages)

- [x] **12. Test passage reranking offline.** MiniLM moved focus to rank 7 and left fetch-helper at 19. Questions with a previously marked supporting passage in the top five fell from 15/18 to 10/18. On the row-count candidate pages the keyed loop ranked 106/190. [Reranking experiment](../evals/reports/react-answers-25.md#offline-cross-encoder-reranking)

- [x] **13. Review alternate passages for the five displaced cases.** Four still had direct or adaptable support. The chat-scroll question lost the ref lookup and scrolling example. [Five-case review](../evals/reports/react-answers-25.md#alternate-evidence-in-the-five-displaced-cases)

- [x] **14. Review alternate evidence for the original misses.** Row count still lacks the loop and focus still lacks mount timing. The fetch-helper prompt combines a working local-helper example with an explanation of unstable dependencies. [Three-case review](../evals/reports/react-answers-25.md#alternate-evidence-for-the-three-original-misses)

- [x] **15. Replay the fetch-helper question.** The reranked answer still called the outer helper and credited cleanup with preventing the request loop. Kept dense ordering. [Answer review](../evals/reports/react-answers-25.md#fetch-helper-answer-with-reranked-passages)

- [x] **16. Test the answer self-check.** One miss was fixed, three earlier passes regressed and correct abstentions stayed at 6/7. Kept v0.1 (13/18 versus 11/18). [Full regression review](../evals/reports/react-answers-25.md#gpt-41-answer-self-check)

- [x] **17. Evaluate the frozen system on fresh questions.** On nine previously unused post IDs, GPT-4.1 gave four complete, supported answers out of six and declined all three controls. [Fresh pilot grades](../evals/reports/react-fresh-09.md)

- [x] **18. Compare pinned cross-encoders with aligned page selection.** Dense + BGE missed the MRR gate. Hybrid + BGE met it on the 18 assistant-reviewed questions (0.7778 MRR, 0.9444 recall), with 15.80 s p95 reranking latency. Kept dense as the baseline. All three reranked access configurations returned zero leaks. [Results, ranks and latency](../evals/reports/rerank-comparison.md)

- [x] **19. Check hybrid + BGE on frozen pilot questions.** On six answerable cases, MRR improved but recall@5 fell to 0.7500 from 0.8333. Kept dense for serving. [Fresh rank comparison](../evals/reports/serving-fresh-rankers.json)
- [x] **20. Complete ingestion and serve grounded answers.** Verified a cold build and repeat import, added signed-persona answer generation and dense search, and tested all selected prompt passages in 51 access cases. [Pipeline acceptance](../evals/reports/serving-pipeline.md)
- [x] **21. Compare answer contexts on both frozen sets.** Adding up to two high-ranking sibling passages improved the strict answer count. Kept the existing chunker and v0.1 prompt. [Per-case grades](../evals/reports/serving-answer-grades.json)

- [x] **22. Validate on previously unused questions and a mixed workload.** Reviewed 15 fresh responses under three-worker concurrency. Measured 4.05 s p95 and $0.00451 uncached mean model cost. Two citation support failures remain. [Results and limits](../evals/reports/serving-holdout.md)

- [x] **23. Address the two citation support failures.** The context answer cited the fallback rule and the R2 backup answer distinguished retention from restore availability. Replaying all 15 cases found one listener cleanup citation regression. [Citation follow-up](../evals/reports/serving-holdout.md#citation-follow-up--2026-12-10)

- [x] **24. Address the listener cleanup citation regression.** Added one targeted revision for uncited method examples. The listener answer cited the removal example, all 15 regression cases passed, and four fresh code cases passed. [Results and limits](../evals/reports/serving-holdout.md#listener-citation-fix--2026-12-10)

- [x] **25. Start the M8 chat workflow.** Served chat from FastAPI at /chat, linked inline citations to numbered passages, and distinguished abstentions from withheld answers. Verified guest, R1 and R2 access in Chrome. [Run Nimbus chat](../apps/api/README.md#start-the-answer-service)

- [x] **26. Continue M8 chat delivery.** Added response streaming with progress and checked answer text, plus persistent helpfulness votes by answer and access scope. Verified guest and both signed-in regions and tested vote ownership. [Chat API and feedback](../apps/api/README.md#start-the-answer-service)

- [x] **27. Add M8 readiness, metrics and rate limits.** Added dependency readiness, Prometheus answer metrics and shared Redis budgets for the JSON and streaming routes. Verified live readiness, guest and signed-in limits, and concurrent admission. [Operations and configuration](../apps/api/README.md#readiness-metrics-and-answer-limits)

- [x] **28. Start the M9 ticket agent.** Connected the six-topic catalog to Redis drafts and explicit confirmation. Verified signed ownership, region isolation, billing queues, stale draft rejection and retry without duplicate tickets. [Ticket API](../apps/api/README.md#ticket-drafts-and-confirmation)

- [x] **29. Connect the ticket workflow to chat.** Added entry points after abstention and negative feedback, plus a direct ticket action. Verified guest sign-in, topic selection, private draft editing, review, and explicit R1 and R2 submission in Chrome. [Ticket workflow](../apps/api/README.md#ticket-drafts-and-confirmation)

- [x] **30. Add M11 trace review and monitoring.** Added consented, masked records, admin review with regional scope, a rolling seven-day sample, 14-day retention, and two Grafana panels. Verified the panels with synthetic human judgments. [Trace review and Grafana](../apps/api/README.md#trace-review-and-grafana)

- [x] **Submission snapshot.** Prepared the final report and captured a six-step walkthrough. Reverified guest and R2 access, numbered evidence, and explicit confirmation before ticket persistence. [Report](FINAL_REPORT.md) · [Demo](DEMO.md)

## Next step

- [ ] **31. Calibrate the judge and begin the final evaluation.** Build the reviewed calibration set, verify the judge meets the existing thresholds, then run the answer and ticket evaluation suites. [M12 plan](IMPLEMENTATION_PLAN.md#milestones)

## How to check or record a step

Start with the linked evidence beside the step. For a single question, use its Stack Overflow ID to match the expected answer in the review packet to the grading notes in the answer report. To reproduce the baseline, use the [evaluation runbook](../evals/README.md#local-answer-prototype).

After an experiment, append the date, what changed, how it was checked, the result and the decision to the [project log](PROJECT_LOG.md). Put per-question details and trace IDs in the evaluation report. Then mark the step complete here and record the next open step. Longer-term milestones are in the [implementation plan](IMPLEMENTATION_PLAN.md).
