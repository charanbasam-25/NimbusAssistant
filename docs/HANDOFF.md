# Nimbus handoff

Updated 2026-12-11. The published capstone covers documentation answers,
scoped retrieval, and confirmation-only support tickets. [README](../README.md) · [Final report](FINAL_REPORT.md)

## Next step

Collect owner grades on the separate unedited-answer packet before measuring
v4 performance on naturally occurring failures. Track that work and the
remaining release items in the [shared review checklist](OPEN_ISSUES.md).

## Verified on GitHub

- Submitted index reproduced 94.44% Recall@5. [Index verification](../evals/reports/serving-pipeline.md#recall5-index-verification)
- Milestone 31 is complete. The frozen v4 runner, masked inputs, and owner
  labels were released at `0dc048d`. Frozen v4 matched 27/28 held-out labels.
  The 95% Wilson intervals are 0.717–0.989 TPR and 0.758–1.000 TNR. Only the
  point estimates meet the 0.85 gate. All 12 held-out failures were planted
  edits.
  [Runnable judge and labels](../evals/datasets/capstone-judge/README.md)
- Manual and assisted routes each passed 30/30 trials on 10 scenarios (7 decided
  by rules). The routing release passed 49 focused tests (37 ticket and 12
  auth) and signed ticket integration.
  [Routing report](../evals/reports/ticket-drafting-routing-2026-12-11.md)

For previous decisions, search the [project log](PROJECT_LOG.md) by topic.
