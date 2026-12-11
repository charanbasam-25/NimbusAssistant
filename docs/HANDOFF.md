# Nimbus handoff

Updated 2026-12-12. The published capstone covers documentation answers,
scoped retrieval, and confirmation-only support tickets. [README](../README.md) · [Final report](FINAL_REPORT.md)

## Next step

The React capstone review is complete. Keep frozen v4 as the default and use
the [inline README GIF](../README.md#demo) for the demo.
[React judge comparison](../evals/reports/judge-react-unedited-holdout-2026-12-11.md)

## Verified on GitHub

- Submitted index reproduced 94.44% Recall@5. [Index verification](../evals/reports/serving-pipeline.md#recall5-index-verification)
- Milestone 31 is complete. The frozen v4 runner, masked inputs, and owner
  labels were released at `0dc048d`. Frozen v4 matched 27/28 held-out labels.
  The 95% Wilson intervals are 0.717–0.989 TPR and 0.758–1.000 TNR. Only the
  point estimates meet the 0.85 gate. All 12 held-out failures were planted
  edits.
  [Runnable judge and labels](../evals/datasets/capstone-judge/README.md)
- The separate hosted frozen v4 run on unedited answers agreed with 5/8
  owner labels. It accepted all four owner passes and missed three of four
  owner failures. The original held-out result is unchanged.
  [Supplemental report](../evals/reports/capstone-judge-unedited-v4-2026-12-11.md)
- Opt-in v6 rejected the three known false passes on local Phi-3. On the
  fresh synthetic packet, hosted v4 and v6 each matched all 12 owner labels.
  Frozen v4 remains the default.
  [Development results](../evals/reports/judge-quoted-meaning-development-2026-12-11.md) · [Hosted comparison](../evals/reports/judge-quoted-meaning-holdout-2026-12-11.md)
- The React-only owner comparison finished on local Phi-3. Both v4 and v6
  matched 3/6 labels. V6 fixed one false pass and introduced one false fail.
  V4 remains the default. [React results](../evals/reports/judge-react-unedited-holdout-2026-12-11.md)
- Ticket refinements cover additional takeover wording and preserve app names
  entered by the user. The signed integration verified explicit confirmation.
  The local routing replay reproduced all 60 verdicts with zero unexpected
  writes. [Routing report](../evals/reports/ticket-drafting-routing-2026-12-11.md)
- Manual and assisted routes each passed 30/30 trials on 10 scenarios (7 decided
  by rules). The routing release passed 49 focused tests (37 ticket and 12
  auth) and signed ticket integration.
  [Routing report](../evals/reports/ticket-drafting-routing-2026-12-11.md)

For previous decisions, search the [project log](PROJECT_LOG.md) by topic.
