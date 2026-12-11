# Capstone review issues

Source: the six issues from the review of commit `0dc048d`, pasted into the
build chat. This checklist tracks fixes available to the reviewer on GitHub.
Tick an item when its fix is published and link the evidence. Local work is
marked separately so it can be published as a batch.

1. [ ] **Provide a three-minute demo video.** A narrated MP4 is ready locally.
   Publish it with the demo notes and keep the existing GIF inline in the README.
2. [ ] **Explain the judge's uncertainty and add unedited cases.** The Wilson
   intervals are documented locally. Eight archived, unedited answers are
   frozen for owner review. Publish the notes and keep scoring pending until
   the owner grades the packet and authorizes any hosted judge calls.
3. [ ] **State the scope of the ticket benchmark.** Publish the note that ten
   distinct scenarios ran three times each, with seven routed by server rules.
   Preserve the original 66/90 reference-reply result and 51/69 topic result
   alongside the targeted 30/30 follow-up. The edits are ready locally.
4. [ ] **Reconcile handoff, release test totals, and reviewer provenance.** This
   handoff records that v4 calibration is complete and points to the routing
   release's 49 focused tests. The final report's 241-test snapshot entry and
   judge packet's dated owner attribution are ready locally.
5. [ ] **Optional routing and app-name edge cases.** Check reports expressed
   as unexplained account changes. Verify how the validator handles a legitimate
   app whose name resembles a placeholder, such as `Test App`.
6. [x] **Keep v5 prompt examples out of its holdout.** The published judge
   scores use frozen v4. If v5 is evaluated, treat questions used in its
   prompt examples as development and score a disjoint packet. [Published judge](../evals/datasets/capstone-judge/README.md)
