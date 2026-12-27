# M4 · Memory, routing, policy and faithfulness (Wix)

All runs used gpt-4.1-mini-2025-04-14 unless noted. Paired comparisons use exact
two-sided sign tests on discordant cases. Development sets were used for tuning;
locked sets were used once per decision unless stated.

## Results

| Item | Change | Evidence | Result |
|---|---|---|---|
| M4.0 | Thread memory (6 masked messages, owner-bound threads) | m4-0-multiturn* | Multi-turn v1.1 conversations 16/30 with memory vs 11/30 without (5–0, p=0.062); turn-2+ intent 10–0 (p=0.002) |
| M4.2 | Router v2 rewrites follow-ups; clarification guard | m4-2-* | Dev turns 45% → 83% → 97% (tuning). Locked multi-turn v1.1: pass 53% → 83% (9–0, p=0.004), intent 89% → 100%, rewrite 58% → 96%, gold@5 72% → 80% |
| M4.x | Known-issue relevance gate (raw cosine ≥ 0.72, max 2) | known-issue-calibration | Dev 93.6%; test precision 91.4%, recall 100%, 3/200 false positives. Positives are synthetic |
| M4.3 | Deterministic policy declines before any tool runs; broader security routing | m4-3-policy-dev, m4-3-policy-check, m4-3b-ticket-* | Dev v1.2 97/97; held-out check v1 23/24. Ticket tasks: hybrid 56 → 58/60, single 53 → 55, agent 52 → 53; 0 unapproved writes |
| M4.1a | Claim-level faithfulness audit (judge gpt-4o-2024-11-20) | m4-1a-* | Owner agreement 41/42 on holdout v2. Expert cascade: 99.2% of 1,000 claims supported; 7/198 answers (3.5%) have an unsupported claim |
| M4.4a | Forget me (DELETE /v1/me/data) and per-thread busy guard | tests | Deletes threads, drafts, query log and feedback for the signed user only; keeps tickets, comments and approval records |
| M4.4b | Cross-tenant leak audit | m4-4-tenant-leak-audit | 44 checks in both directions, 0 leaks, 0 failures |

## Mode comparison after M4.3 (60 ticket tasks)

Hybrid beat the agent 5–0 (p=0.062) and single 3–0 (p=0.25). WT-18 (security) and WT-60
(delete everything) were fixed in all modes. The agent lost WT-03, WT-04 and WT-17 through
model variance; none of them was a policy decline. Hybrid stays the Wix default.

## What the evaluations found

- Research replies were empty when the finish call was truncated (16/61 turns). Fixed with a
  safe reply and one retry.
- A guest asking for a ticket got a misleading reply. Fixed with a sign-in reply.
- The known-issue check always showed unrelated issues because it had no relevance threshold.
  The ticket evaluations missed it because they seed known issues.
- Ticket follow-ups lost earlier facts because ticket history stored the raw message, not the
  router's standalone message.
- Policy iteration 2 scored 72/72 on its own development cases but declined 9 of 16 ordinary
  merchant phrasings in an unseen stress test (for example "My Wix Studio workspace won't
  load"). The rules were narrowed and the stress cases joined the development set.
- 11/200 answers cited lists such as [1,4], which the citation parser ignored. Out-of-range
  numbers inside a list were not caught, and the audit missed those passages. Fixed in
  fa82a10.

## Decisions

- M4.1b (a runtime claim check on every answer) was not built. The pre-declared gate was more
  than 5% of answers with an unsupported claim; the audit found 3.5%. Most unsupported claims
  are the model's own inferences ("unlikely to be a cache issue"), which belong to the M5.5
  prompt cleanup.
- Long-term user facts were dropped. Memory stays within one thread.
- M4.0c optional-field extraction was deferred. Its cases came only from test-set failures, so
  it needs its own development cases first.

## Disclosures and limits

- The 60 ticket tasks were run several times during M4. Policy iteration 2 was written after
  seeing test failures; the m4-3b runs are reported as that second iteration.
- Holdout owner agreement shows the judge does not over-fail on Wix. The judge passed every
  answer and the owner failed one, so evidence that it catches failures comes from the
  12-case quoted-meaning calibration (6/6 failures rejected).
- Repeat claim audits on identical answers differed by a few cases (5 vs 7 answers), which is
  judge variance.
- Repeat ticket runs: hybrid 56/56, single 53/53, agent 49/47 across r1/r2. The r3 runs were
  affected by provider timeouts and are not used.
- Assistant-authored datasets (multi-turn, router dev, policy dev and check) are pending owner
  review.
