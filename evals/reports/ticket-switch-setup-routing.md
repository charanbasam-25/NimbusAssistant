# M5.3d explicit ticket setup routing

The [original evaluation](ticket-switch-report.md) excluded TS-15, TS-21, TS-22 and TS-23 because their setups produced answers without field questions. The fix routes explicit ticket prefixes directly to the ticket node for verified single and hybrid users. The step 5 reply-handling code did not change.

The check set was run a second time after this setup-routing fix. Both splits used the same locked cases and gpt-4.1-mini-2025-04-14 with router v2. The new traces include setup intent and the first 200 characters of the reply. A null setup intent indicates that the router was bypassed.

| Run | Setup failures | Continued correctly | Correct exit intent | Resume |
| --- | ---: | ---: | ---: | --- |
| [Dev, step 5](ticket-switch-dev-1/results.jsonl) | 1/16 | 8/8 | 7/7 | Passed |
| [Dev after fix](ticket-switch-dev-2/results.jsonl) | 0/16 | 8/9 | 6/7 | Passed |
| [Check, step 5](ticket-switch-check/results.jsonl) | 3/8 | 2/2 | 3/3 | — |
| [Check-2](ticket-switch-check-2/results.jsonl) | 0/8 | 4/4 | 3/4 | — |

All 24 setups asked a field question. TS-15 and TS-23 reached the app selector. TS-21 and TS-22 reached the store issue selector. There were no remaining setup failures.

Dev fell below the earlier 95% continuation and 90% exit thresholds. TS-05 exited as how_to when the user asked what a domain name meant. TS-12 continued when the user asked how to add a contact form. Both replies reached the router, as in the first dev iteration. TS-16 resumed successfully.

Check-2 met the previous tolerance of zero false exits and at most one missed exit. TS-22 exited with out_of_scope instead of how_to. The runner counts an incorrect exit intent as a missed exit. The second check measures the same examples after the setup change.

Multi-turn v1.1 held at [28/30 before](ticket-switch-multiturn/summary.json) and [28/30 after](ticket-switch-multiturn-2/summary.json). MT-11 and MT-13 missed the expected source in the top five on turn two in both runs. The rerun recorded zero writes.
