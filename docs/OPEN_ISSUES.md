# Capstone review issues

The December 11, 2026 rubric review used commit `0dc048d`. Tick a fix
when it is published and link its evidence.

## Open

- [ ] **Narrated demo.** Publish the narrated video and keep the existing GIF
  inline in the README.
- [ ] **Optional ticket follow-up.** Review takeover phrasing, explicitly entered
  app names, and how the benchmarks describe rejected confirmation.

## Resolved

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
