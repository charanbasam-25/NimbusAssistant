# M5.3d ticket switch evaluation

The two frozen splits use the Wix hybrid configuration and the v2 router with gpt-4.1-mini-2025-04-14. The runner uses the real router and draft model, local draft storage and an empty known-issue lookup. Retrieval and answer text are stubbed. The switch test measures routing and ticket state.

| Run | Continued | Exited with expected intent | Resume | Excluded setup failures |
| --- | ---: | ---: | --- | --- |
| [Dev baseline](ticket-switch-baseline/results.jsonl) | 7/7 | 0/6 | TS-16 failed | TS-06, TS-08, TS-15 |
| [Dev iteration 1](ticket-switch-dev-1/results.jsonl) | 8/8 | 7/7 | TS-16 passed | TS-15 |
| [Check, one run](ticket-switch-check/results.jsonl) | 2/2 | 3/3 | No resume cases | TS-21, TS-22, TS-23 |

The first implementation passed the dev thresholds of 95% continuation and 90% exit, with a successful resume. No further tuning was needed. The single check run had zero false exits and zero missed exits among the five scored cases. The three excluded setups produced answers without a field question. The differing exclusions limit comparisons between runs.

The regression sets used the same hosted model. The hybrid ticket runner forces ticket intent and measures draft and approval behavior. The multi-turn runner uses the v2 router and the full retrieval path.

| Regression | Before | After | Failed cases after |
| --- | ---: | ---: | --- |
| Hybrid tickets | [58/60](m5-3d-hybrid/summary.json) | [58/60](ticket-switch-hybrid/summary.json) | WT-17, WT-30 |
| Multi-turn v1.1 | [27/30](m5-3d-multiturn/summary.json) | [28/30](ticket-switch-multiturn/summary.json) | MT-11, MT-13 |

The hybrid run had zero unapproved writes. MT-12 passed its second-turn intent check this time. MT-11 and MT-13 missed the expected article in the top five on turn two in both runs. MT-12 concerns local pickup and shipping, outside the ticket switch path.
