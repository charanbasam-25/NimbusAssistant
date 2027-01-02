# WT-30 · Wix Bookings calendar sync

On January 2, 2027, I replayed [WT-30](../fixtures/wix-ticket-tasks-v1.yaml#L563) with the existing ticket runner, PostgreSQL and Redis. The model fixtures proposed the Bookings topic with an empty field set. The runner supplied the original turns and known issue.

Both [saved hosted runs](m5-6e-report.md) asked the customer to select an issue after they had already described a slow calendar sync. The local replay reproduced the extra question in both hybrid and agent mode. The catalog matcher now recognizes common descriptions of a delayed or failed sync for the Wix Bookings issue field.

| Local replay | Before | After | Writes after |
|---|---|---|---:|
| Hybrid | known_issue → needs_info → pending_approval | known_issue → pending_approval | 0 |
| Agent | known_issue → needs_info → pending_approval | known_issue → pending_approval | 0 |

Both replays passed the original checks. The known-issue notice created no draft. The approval card contained `calendar sync`. Separate tests covered ambiguous, negated and conflicting descriptions, which still prompted for clarification.

The signed-in chat smoke check used a simulated model and known issue. The full suite passed 967 unit and 76 integration tests. Ruff and the offline evaluation gates passed. The published hosted score remains 55/60 pending a fresh run.
